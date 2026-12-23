"""Interface en ligne de commande pour `methode-reseau-regions/`.

Commandes :
- `extraire-caches` : extrait les super-regions 2 mm en `.npz` compacts sous `GARDE_VERITE` (`verite_open_count = 0`).
- `entrainer`       : entraine `RegionPhysGNN` sur le simulateur GPU a la volee (`0 Go` EXR).
- `evaluer`         : calibre hors banc (`rock` + spheres), predit sous `GARDE_VERITE` (`verite_open_count = 0`),
                      puis note par `donnees.evaluation` sur `gt_annote = (gt > 0) & (gt < 255)` sans `purete`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import torch

from reseau_regions.entrainement import entrainer_modele
from reseau_regions.evaluation import charger_verite_pose, noter_carte
from reseau_regions.garde import GARDE_VERITE, verifier_scene_autorisee
from reseau_regions.geometrie import calibrer_echelle_spheres
from reseau_regions.modele import RegionPhysGNN
from reseau_regions.photometrie import charger_regions_npz, extraire_regions_multi_vues_modes
from reseau_regions.solveur import calibrer_seuils_hors_banc, inferer_reseau, segmenter_regions
from reseau_regions.types import ConfigPhotometrie, ConfigSolveur, DonneesRegions

SCENES_D8_MULTI: tuple[tuple[str, str, str], ...] = (
    ("synthetic-cluster", "s01_sphere_coupee", "d8"),
    ("synthetic-cluster", "s02c_bande", "d8"),
    ("synthetic-cluster", "s03_croisement", "d8"),
    ("synthetic-cluster", "s06a_reflets", "d8"),
    ("synthetic-cluster", "s07_bol", "d8"),
    ("martine", "moka_pot", "d8"),
)
SCENES_D8_HOMOG: tuple[tuple[str, str, str], ...] = (
    ("martine", "rock", "d8"),
    ("synthetic-cluster", "s04_facettes", "d8"),
    ("synthetic-cluster", "s06b_rugosite_variable", "d8"),
)
SPHERES_CALIB: tuple[tuple[str, str, str], ...] = (
    ("spheres", "lambertian", "d4"),
    ("spheres", "specular", "d4"),
)


def _ecrire_json(chemin: Path, payload: Any) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(f"{chemin.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, chemin)


def _charger_ou_mesurer_echelle(cache_dir: Path) -> tuple[float, float, float]:
    f_ech = cache_dir / "echelle_spheres.json"
    if f_ech.is_file():
        info = json.loads(f_ech.read_text(encoding="utf-8"))
        return tuple(float(x) for x in info["echelle_rvb"])
    info = calibrer_echelle_spheres()
    _ecrire_json(f_ech, info)
    return tuple(float(x) for x in info["echelle_rvb"])


def _cle_cache_nom(jeu: str, objet: str, tier: str, n_vues: int, mode: str) -> str:
    return f"{jeu}__{objet}__{tier}__v{n_vues}__{mode}"


def cmd_extraire_caches(
    cache_dir: Path,
    vues: tuple[int, ...] = (8, 1),
    modes: tuple[str, ...] = ("geo", "geo_albedo"),
    inclure_sneakers: bool = False,
    taille_mm_d8: float = 1.4,
) -> dict[str, Any]:
    """Extrait tous les caches `.npz` compacts sous `GARDE_VERITE` (zero lecture de `verite/`)."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    with GARDE_VERITE:
        echelle_rvb = _charger_ou_mesurer_echelle(cache_dir)
        index: dict[str, Any] = {
            "echelle_rvb": list(echelle_rvb),
            "vues": list(vues),
            "modes": list(modes),
            "taille_mm_d8": float(taille_mm_d8),
            "fichiers": {},
        }
        toutes = (*SPHERES_CALIB, *SCENES_D8_HOMOG, *SCENES_D8_MULTI)
        if inclure_sneakers:
            toutes = (*toutes, ("martine", "sneakers", "d4"))

        for jeu, objet, tier in toutes:
            verifier_scene_autorisee(objet)
            micro = (objet == "sneakers")
            taille_mm = float(taille_mm_d8) if tier == "d8" else 2.0
            vues_obj = [8] if objet == "sneakers" else list(vues)
            cfgs: dict[str, ConfigPhotometrie] = {}
            for m in modes:
                cfgs[m] = ConfigPhotometrie(
                    taille_region_mm=taille_mm,
                    mode_decoupage=m,
                    echelle_rvb=echelle_rvb,
                    calculer_micro_pentes=micro,
                )
                if objet == "s03_croisement":
                    cfgs[f"{m}_recol"] = ConfigPhotometrie(
                        taille_region_mm=taille_mm,
                        mode_decoupage=m,
                        echelle_rvb=echelle_rvb,
                        calculer_micro_pentes=micro,
                        recoloration_graine=42,
                    )
            res = extraire_regions_multi_vues_modes(
                jeu=jeu, objet=objet, vues_liste=vues_obj, cfgs=cfgs, tier=tier, pose_cible=0, cache_dir=cache_dir,
            )
            for (v, cle_m), d in res.items():
                h = d.meta["hash_config"]
                nom_f = f"regions_{jeu}_{objet}_{tier}_v{v}_{cle_m}_{h}"
                index["fichiers"][_cle_cache_nom(jeu, objet, tier, v, cle_m)] = nom_f
                print(f"[cache] {jeu}/{objet} ({tier}, V={v}, {cle_m}, {taille_mm:.1f}mm) -> R={d.n_regions}, E={len(d.aretes)}, {d.meta.get('duree_s', 0):.1f}s", flush=True)

            # Calibration dediee micro-pentes : extraire aussi `rock` avec `calculer_micro_pentes=True` (coherence 100 % avec sneakers)
            if inclure_sneakers and objet == "rock" and 8 in vues:
                cfgs_mr = {
                    f"{m}_mr": ConfigPhotometrie(
                        taille_region_mm=taille_mm,
                        mode_decoupage=m,
                        echelle_rvb=echelle_rvb,
                        calculer_micro_pentes=True,
                    )
                    for m in modes
                }
                res_mr = extraire_regions_multi_vues_modes(
                    jeu=jeu, objet=objet, vues_liste=[8], cfgs=cfgs_mr, tier=tier, pose_cible=0, cache_dir=cache_dir,
                )
                for (v, cle_m), d in res_mr.items():
                    h = d.meta["hash_config"]
                    nom_f = f"regions_{jeu}_{objet}_{tier}_v{v}_{cle_m}_{h}"
                    index["fichiers"][_cle_cache_nom(jeu, objet, tier, v, cle_m)] = nom_f
                    print(f"[cache] {jeu}/{objet} ({tier}, V={v}, {cle_m}, {taille_mm:.1f}mm) -> R={d.n_regions}, E={len(d.aretes)}, {d.meta.get('duree_s', 0):.1f}s", flush=True)

        verite_cnt = len(GARDE_VERITE.ouvertures)
    index["verite_open_count"] = verite_cnt
    index["duree_s"] = round(time.perf_counter() - t0, 2)
    _ecrire_json(cache_dir / "index_caches.json", index)
    if verite_cnt != 0:
        raise RuntimeError(f"verite_open_count non nul ({verite_cnt}) lors de l'extraction !")
    return index


def _charger_depuis_index(cache_dir: Path, index: dict[str, Any], jeu: str, objet: str, tier: str, n_vues: int, mode: str) -> DonneesRegions:
    verifier_scene_autorisee(objet)
    cle = _cle_cache_nom(jeu, objet, tier, n_vues, mode)
    nom_f = index["fichiers"].get(cle)
    if not nom_f:
        raise KeyError(f"Cache absent de l'index : {cle}")
    d = charger_regions_npz(cache_dir / nom_f)
    if d is None:
        raise FileNotFoundError(f"Cache .npz illisible : {cache_dir / nom_f}")
    return d


def cmd_evaluer(
    ckpt_path: Path,
    cache_dir: Path,
    out_dir: Path,
    vues: tuple[int, ...] = (8, 1),
    modes: tuple[str, ...] = ("geo_albedo", "geo"),
    poids_varpro_list: tuple[float, ...] = (0.0, 0.35),
    device_str: str = "cpu",
    inclure_sneakers: bool = False,
    masque_29: bool = False,
) -> dict[str, Any]:
    """Calibration hors banc + prediction gelee (`verite_open_count == 0`) + notation exacte `donnees.evaluation`."""
    cache_dir = Path(cache_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device(device_str if (device_str == "cpu" or torch.cuda.is_available()) else "cpu")

    index = json.loads((cache_dir / "index_caches.json").read_text(encoding="utf-8"))
    st = torch.load(ckpt_path, map_location=device, weights_only=False)
    modele = RegionPhysGNN().to(device)
    modele.load_state_dict(st["model"])
    modele.eval()

    # Phase 1 : calibration et predictions STRICTEMENT sous GARDE_VERITE (zero acces verite/)
    calibrations: dict[str, Any] = {}
    predictions_cartes: dict[str, tuple[np.ndarray, np.ndarray, dict[str, Any]]] = {}
    spheres_resultats: dict[str, Any] = {}

    with GARDE_VERITE:
        for v in vues:
            for mode in modes:
                d_rock = _charger_depuis_index(cache_dir, index, "martine", "rock", "d8", v, mode)
                d_sl = _charger_depuis_index(cache_dir, index, "spheres", "lambertian", "d4", v, mode)
                d_ss = _charger_depuis_index(cache_dir, index, "spheres", "specular", "d4", v, mode)

                cibles = list(SCENES_D8_HOMOG) + list(SCENES_D8_MULTI)
                inclure_mr = inclure_sneakers and v == 8 and (_cle_cache_nom("martine", "rock", "d8", 8, f"{mode}_mr") in index["fichiers"])
                if inclure_sneakers and v == 8:
                    cibles.append(("martine", "sneakers", "d4"))

                # Pre-inference unique du reseau par (v, mode, scene) partagee entre pur neuronal et hybride
                cache_d: dict[str, DonneesRegions] = {}
                cache_preds: dict[str, dict[str, np.ndarray]] = {}
                for jeu, objet, tier in cibles:
                    d_obj = _charger_depuis_index(cache_dir, index, jeu, objet, tier, v, mode)
                    cache_d[objet] = d_obj
                    cache_preds[objet] = inferer_reseau(modele, d_obj, device=device, masque_29=masque_29)
                    if objet == "s03_croisement":
                        d_rec = _charger_depuis_index(cache_dir, index, jeu, objet, tier, v, f"{mode}_recol")
                        cache_d[f"{objet}_recol"] = d_rec
                        cache_preds[f"{objet}_recol"] = inferer_reseau(modele, d_rec, device=device, masque_29=masque_29)
                if inclure_mr:
                    d_rock_mr = _charger_depuis_index(cache_dir, index, "martine", "rock", "d8", 8, f"{mode}_mr")
                    cache_d["rock_mr"] = d_rock_mr
                    cache_preds["rock_mr"] = inferer_reseau(modele, d_rock_mr, device=device, masque_29=masque_29)

                for pvp in poids_varpro_list:
                    tag = f"v{v}_{mode}_vp{int(round(pvp * 100)):02d}"
                    cfg_base = ConfigSolveur(poids_varpro=float(pvp), masque_29=masque_29)
                    cal = calibrer_seuils_hors_banc(
                        modele, d_rock, donnees_sphere_lamb=d_sl, donnees_sphere_spec=d_ss,
                        cfg_base=cfg_base, device=device,
                    )
                    calibrations[tag] = cal
                    cfg_fin = replace(cfg_base, tau_loc=cal["tau_loc"], tau_glob=cal["tau_glob"])
                    spheres_resultats[tag] = {
                        "k_lambertian": cal["k_nulls"]["sphere_lambertian"],
                        "k_specular": cal["k_nulls"]["sphere_specular"],
                        "sep_lamb_spec": round(cal["sep_spheres_lamb_spec"], 4),
                    }
                    print(f"[cal] {tag:22s} | tau={cal['tau_loc']:.3f} (min_k1={cal['tau_min_k1']:.3f}, sep_sph={cal['sep_spheres_lamb_spec']:.3f}, k_nulls={cal['k_nulls']})", flush=True)

                    cfg_mr = cfg_fin
                    if inclure_mr:
                        cal_mr = calibrer_seuils_hors_banc(
                            modele, cache_d["rock_mr"], donnees_sphere_lamb=d_sl, donnees_sphere_spec=d_ss,
                            cfg_base=cfg_base, device=device,
                        )
                        calibrations[f"{tag}_mr"] = cal_mr
                        cfg_mr = replace(cfg_base, tau_loc=cal_mr["tau_loc"], tau_glob=cal_mr["tau_glob"])
                        print(f"[cal] {tag + '_mr':22s} | tau={cal_mr['tau_loc']:.3f} (min_k1={cal_mr['tau_min_k1']:.3f}, sep_sph={cal_mr['sep_spheres_lamb_spec']:.3f}, k_nulls={cal_mr['k_nulls']})", flush=True)
                        res_rmr = segmenter_regions(modele, cache_d["rock_mr"], cfg_mr, device=device, preds_cache=cache_preds["rock_mr"])
                        predictions_cartes[f"{tag}__rock_mr"] = (
                            res_rmr.carte_pixels,
                            cache_d["rock_mr"].masque,
                            {"jeu": "martine", "objet": "rock", "tier": "d8", "micro_pentes": True, "k_pred_reg": res_rmr.n_groupes, **res_rmr.meta},
                        )

                    for jeu, objet, tier in cibles:
                        d_obj = cache_d[objet]
                        cfg_use = cfg_mr if (objet == "sneakers" and inclure_mr) else cfg_fin
                        res = segmenter_regions(modele, d_obj, cfg_use, device=device, preds_cache=cache_preds[objet])
                        predictions_cartes[f"{tag}__{objet}"] = (
                            res.carte_pixels,
                            d_obj.masque,
                            {"jeu": jeu, "objet": objet, "tier": tier, "k_pred_reg": res.n_groupes, **res.meta},
                        )
                        if objet == "s03_croisement":
                            d_rec = cache_d[f"{objet}_recol"]
                            res_r = segmenter_regions(modele, d_rec, cfg_fin, device=device, preds_cache=cache_preds[f"{objet}_recol"])
                            predictions_cartes[f"{tag}__{objet}_recol"] = (
                                res_r.carte_pixels,
                                d_rec.masque,
                                {"jeu": jeu, "objet": objet, "tier": tier, "recol": True, "k_pred_reg": res_r.n_groupes, **res_r.meta},
                            )

        verite_open_count = len(GARDE_VERITE.ouvertures)

    if verite_open_count != 0:
        raise RuntimeError(f"Fuite verite/ detectee : verite_open_count={verite_open_count}")

    # Phase 2 : notation exacte hors GARDE_VERITE via donnees.evaluation (gt_annote = (gt > 0) & (gt < 255), sans purete)
    gt_cache: dict[tuple[str, str, str], np.ndarray] = {}
    rapport: dict[str, Any] = {
        "checkpoint": str(ckpt_path),
        "ckpt_step": int(st.get("step", -1)),
        "masque_local_deg": 29 if masque_29 else None,
        "verite_open_count": verite_open_count,
        "calibrations": calibrations,
        "spheres": spheres_resultats,
        "variantes": {},
    }

    for v in vues:
        for mode in modes:
            for pvp in poids_varpro_list:
                tag = f"v{v}_{mode}_vp{int(round(pvp * 100)):02d}"
                scenes_res: dict[str, Any] = {}
                aris_m, mious_m, msyms_m, f1s_m = [], [], [], []

                cibles = list(SCENES_D8_HOMOG) + list(SCENES_D8_MULTI)
                if inclure_sneakers and v == 8:
                    cibles.append(("martine", "sneakers", "d4"))

                for jeu, objet, tier in cibles:
                    if (jeu, objet, tier) not in gt_cache:
                        gt_arr, _ = charger_verite_pose(jeu, objet, tier=tier, pose=0)
                        gt_cache[(jeu, objet, tier)] = gt_arr
                    gt_arr = gt_cache[(jeu, objet, tier)]
                    carte, masque, meta_p = predictions_cartes[f"{tag}__{objet}"]
                    m_sc = noter_carte(carte, masque, gt_arr)
                    scenes_res[objet] = m_sc
                    if any(obj == objet for _, obj, _ in SCENES_D8_MULTI):
                        aris_m.append(m_sc["ari"])
                        mious_m.append(m_sc["miou"])
                        msyms_m.append(m_sc["miou_sym"])
                        if m_sc["f1_b1"]["f1"] is not None:
                            f1s_m.append(m_sc["f1_b1"]["f1"])

                    if objet == "s03_croisement":
                        carte_r, masque_r, _ = predictions_cartes[f"{tag}__{objet}_recol"]
                        m_rec = noter_carte(carte_r, masque_r, gt_arr)
                        m_rec["delta_ari"] = float(abs(m_rec["ari"] - m_sc["ari"]))
                        scenes_res["s03_croisement_recol"] = m_rec

                if f"{tag}__rock_mr" in predictions_cartes:
                    gt_rock = gt_cache[("martine", "rock", "d8")]
                    carte_rmr, masque_rmr, _ = predictions_cartes[f"{tag}__rock_mr"]
                    scenes_res["rock_mr"] = noter_carte(carte_rmr, masque_rmr, gt_rock)

                synthese = {
                    "ari_mean_6multi": float(np.mean(aris_m)) if aris_m else None,
                    "ari_min_6multi": float(np.min(aris_m)) if aris_m else None,
                    "miou_mean_6multi": float(np.mean(mious_m)) if mious_m else None,
                    "msym_mean_6multi": float(np.mean(msyms_m)) if msyms_m else None,
                    "f1_b1_mean_6multi": float(np.mean(f1s_m)) if f1s_m else None,
                    "homog_k1_rock": scenes_res["rock"]["k_pred_total"] == 1,
                    "homog_k1_s04": scenes_res["s04_facettes"]["k_pred_total"] == 1,
                    "homog_k1_s06b": scenes_res["s06b_rugosite_variable"]["k_pred_total"] == 1,
                    "homog_k1_rock_mr": (scenes_res["rock_mr"]["k_pred_total"] == 1) if "rock_mr" in scenes_res else None,
                    "s03_recol_delta_ari": scenes_res["s03_croisement_recol"]["delta_ari"],
                    "s03_recol_k": scenes_res["s03_croisement_recol"]["k_pred_total"],
                    "couverture_min": float(min(s["couverture"] for s in scenes_res.values())),
                    "couverture_gt_min": float(min(s["couverture_gt"] for s in scenes_res.values())),
                    "n_gt_hors_masque_max": int(max(s["n_gt_hors_masque"] for s in scenes_res.values())),
                }
                rapport["variantes"][tag] = {"synthese": synthese, "scenes": scenes_res}
                print(
                    f"[eval] {tag:22s} | ARI6={synthese['ari_mean_6multi']:.3f} (min={synthese['ari_min_6multi']:.3f}) "
                    f"mIoU={synthese['miou_mean_6multi']:.3f} mSym={synthese['msym_mean_6multi']:.3f} | "
                    f"K1(rock/s04/s06b)={int(synthese['homog_k1_rock'])}/{int(synthese['homog_k1_s04'])}/{int(synthese['homog_k1_s06b'])} | "
                    f"recol_dARI={synthese['s03_recol_delta_ari']:.4f} (K={synthese['s03_recol_k']}) | cov={synthese['couverture_min']:.3f}",
                    flush=True,
                )

    _ecrire_json(out_dir / "rapport_eval.json", rapport)
    return rapport


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CLI methode reseau-regions")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extraire-caches", help="Extraire les caches compacts .npz sous GARDE_VERITE")
    p_ext.add_argument("--cache-dir", type=Path, default=Path("runs/caches_d8"))
    p_ext.add_argument("--vues", type=int, nargs="+", default=[8, 1])
    p_ext.add_argument("--modes", type=str, nargs="+", default=["geo", "geo_albedo"])
    p_ext.add_argument("--taille-mm-d8", type=float, default=1.4)
    p_ext.add_argument("--sneakers", action="store_true")

    p_tr = sub.add_parser("entrainer", help="Entrainer RegionPhysGNN sur simulateur GPU")
    p_tr.add_argument("--out-dir", type=Path, default=Path("runs/train_v1"))
    p_tr.add_argument("--steps", type=int, default=2500)
    p_tr.add_argument("--graphs-per-step", type=int, default=4)
    p_tr.add_argument("--lr", type=float, default=4e-4)
    p_tr.add_argument("--seed", type=int, default=42)
    p_tr.add_argument("--device", type=str, default="cuda")
    p_tr.add_argument("--no-amp", action="store_true")
    p_tr.add_argument("--max-minutes", type=float, default=25.0)
    p_tr.add_argument("--eval-every", type=int, default=250)
    p_tr.add_argument("--no-resume", action="store_true")

    p_ev = sub.add_parser("evaluer", help="Calibrer hors banc, predire (verite=0) et noter")
    p_ev.add_argument("--ckpt", type=Path, required=True)
    p_ev.add_argument("--cache-dir", type=Path, default=Path("runs/caches_d8"))
    p_ev.add_argument("--out-dir", type=Path, default=Path("runs/eval_v1"))
    p_ev.add_argument("--vues", type=int, nargs="+", default=[8, 1])
    p_ev.add_argument("--modes", type=str, nargs="+", default=["geo_albedo", "geo"])
    p_ev.add_argument("--poids-varpro", type=float, nargs="+", default=[0.0, 0.35])
    p_ev.add_argument("--device", type=str, default="cpu")
    p_ev.add_argument("--sneakers", action="store_true")
    p_ev.add_argument("--masque-29", action="store_true",
                      help="E010, limiter la première inférence locale aux tranches sous 29° en calibration et prédiction")

    args = ap.parse_args(argv)
    if args.cmd == "extraire-caches":
        cmd_extraire_caches(
            args.cache_dir, vues=tuple(args.vues), modes=tuple(args.modes),
            inclure_sneakers=args.sneakers, taille_mm_d8=args.taille_mm_d8,
        )
    elif args.cmd == "entrainer":
        entrainer_modele(
            out_dir=args.out_dir, steps=args.steps, graphs_per_step=args.graphs_per_step, lr=args.lr,
            seed=args.seed, device_str=args.device, amp=not args.no_amp, max_minutes=args.max_minutes,
            eval_every=args.eval_every, resume=not args.no_resume,
        )
    elif args.cmd == "evaluer":
        cmd_evaluer(
            ckpt_path=args.ckpt, cache_dir=args.cache_dir, out_dir=args.out_dir,
            vues=tuple(args.vues), modes=tuple(args.modes), poids_varpro_list=tuple(args.poids_varpro),
            device_str=args.device, inclure_sneakers=args.sneakers, masque_29=args.masque_29,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
