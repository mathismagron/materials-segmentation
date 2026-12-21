"""Interface en ligne de commande pour `hybride_unifie` (diffusion harmonique certifiee V=1 & V=8).

Sous-commandes :
- `extraire` : genere les caches `.npz` compacts sous `GARDE_VERITE` (`verite_open_count == 0`).
- `calibrer` : calibre `(c_illum_rig, tau_met, delta_glob, delta_loc)` strictement sur `{rock, sphere_lambertian, sphere_specular}`.
- `predire` : execute la diffusion harmonique certifiee sur CPU sous `GARDE_VERITE`.
- `noter` : evalue les cartes gelees via `donnees.evaluation` (`gt_annote = (gt > 0) & (gt < 255)`, sans `purete`).
- `tout` : enchaine `calibrer -> predire -> noter` sur une ou plusieurs valeurs de `V`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any

import numpy as np

from hybride_unifie.cache import BANC_DEFAUT, charger_cache_npz, extraire_cache_scene
from hybride_unifie.calibration import calibrer_hors_banc, seuil_ajout
from hybride_unifie.diffusion import ConfigDiffusion, resoudre_diffusion_certifiee
from hybride_unifie.garde import GARDE_VERITE, verifier_scene_autorisee
from hybride_unifie.recoloration import MODES_P1, VERSION_P1, recolorer_exr
from hybride_unifie.vues import STRATEGIES, choisir_poses

SCENES_BASE: list[tuple[str, str, str]] = [
    ("martine", "rock", "d8"),
    ("martine", "sphere_lambertian", "d4"),
    ("martine", "sphere_specular", "d4"),
    (BANC_DEFAUT, "s06b_rugosite_variable", "d8"),
    (BANC_DEFAUT, "s04_facettes", "d8"),
    (BANC_DEFAUT, "s01_sphere_coupee", "d8"),
    (BANC_DEFAUT, "s02c_bande", "d8"),
    (BANC_DEFAUT, "s03_croisement", "d8"),
    (BANC_DEFAUT, "s06a_reflets", "d8"),
    (BANC_DEFAUT, "s07_bol", "d8"),
    ("martine", "moka_pot", "d8"),
]

SCENES_MULTI_D8: frozenset[str] = frozenset({
    "s01_sphere_coupee",
    "s02c_bande",
    "s03_croisement",
    "s06a_reflets",
    "s07_bol",
    "moka_pot",
})

SCENES_HOMOGENES: frozenset[str] = frozenset({
    "rock",
    "sphere_lambertian",
    "sphere_specular",
    "s04_facettes",
    "s06b_rugosite_variable",
})


def _ecrire_json(chemin: Path, payload: Any) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(f"{chemin.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, chemin)


def _nom_cache(objet: str, tier: str, n_vues: int, suffixe: str = "") -> str:
    suf = f"_{suffixe}" if suffixe else ""
    return f"{objet}_{tier}_v{n_vues}{suf}.npz"


def _poses_imposees(args: argparse.Namespace, jeu: str, objet: str, tier: str, n_vues: int, pose_cible: int = 0):
    """`None` garde la règle historique de chaque étage, sinon les poses sont communes à tous."""
    if args.strategie_vues == "reparties":
        return None
    return choisir_poses(jeu, objet, tier, n_vues, pose_cible=pose_cible, strategie=args.strategie_vues)[0]


def cmd_extraire(args: argparse.Namespace) -> None:
    cache_dir = Path(args.cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cibles = list(SCENES_BASE)
    if args.avec_sneakers:
        cibles.append(("martine", "sneakers", "d4"))
    if args.scenes:
        filtre = set(args.scenes)
        cibles = [s for s in SCENES_BASE if s[1] in filtre]
        if "sneakers" in filtre:
            cibles.append(("martine", "sneakers", "d4"))

    manifeste = {"n_vues": args.n_vues, "taille_mm": args.taille_mm, "scenes": {}, "verite_open_count": 0}
    for jeu, objet, tier in cibles:
        verifier_scene_autorisee(objet)
        out_p = cache_dir / _nom_cache(objet, tier, args.n_vues)
        if out_p.exists() and not args.force:
            c = charger_cache_npz(out_p)
            manifeste["scenes"][objet] = c["meta"]
            continue
        print(f"[extraire] {jeu}/{objet} ({tier}, V={args.n_vues})...", flush=True)
        poses = _poses_imposees(args, jeu, objet, tier, args.n_vues, args.pose_cible)
        c = extraire_cache_scene(
            jeu=jeu,
            objet=objet,
            tier=tier,
            n_vues=args.n_vues,
            pose_cible=args.pose_cible,
            taille_surfel_mm=args.taille_mm,
            ray_backend=args.ray_backend,
            sortie_npz=out_p,
            poses=poses,
            strategie_vues=args.strategie_vues,
        )
        meta = json.loads(str(c["meta_json"].item()))
        manifeste["scenes"][objet] = meta
        manifeste["verite_open_count"] += int(meta.get("verite_open_count", 0))
        print(f"  -> {meta['n_surfels']} surfels, duree={meta['duree_extraction_s']:.1f}s", flush=True)

    if args.avec_recoloration and any(s[1] == "s03_croisement" for s in cibles):
        out_rec = cache_dir / _nom_cache("s03_croisement", "d8", args.n_vues, suffixe="recol")
        if not out_rec.exists() or args.force:
            print(f"[extraire] s03_croisement RECOLORE (V={args.n_vues}, perm=(1,2,0))...", flush=True)
            c_rec = extraire_cache_scene(
                jeu=BANC_DEFAUT,
                objet="s03_croisement",
                tier="d8",
                n_vues=args.n_vues,
                pose_cible=args.pose_cible,
                taille_surfel_mm=args.taille_mm,
                ray_backend=args.ray_backend,
                recolor_perm=(1, 2, 0),
                sortie_npz=out_rec,
                poses=_poses_imposees(args, BANC_DEFAUT, "s03_croisement", "d8", args.n_vues, args.pose_cible),
                strategie_vues=args.strategie_vues,
            )
            meta_r = json.loads(str(c_rec["meta_json"].item()))
            manifeste["scenes"]["s03_croisement_recol"] = meta_r
            manifeste["verite_open_count"] += int(meta_r.get("verite_open_count", 0))
    _ecrire_json(cache_dir / f"manifeste_v{args.n_vues}.json", manifeste)


def cmd_calibrer(args: argparse.Namespace) -> None:
    cache_dir = Path(args.cache_dir)
    out_dir = Path(args.sortie)
    out_dir.mkdir(parents=True, exist_ok=True)
    with GARDE_VERITE:
        c_rock = charger_cache_npz(cache_dir / _nom_cache("rock", "d8", args.n_vues))
        p_sl = cache_dir / _nom_cache("sphere_lambertian", "d4", args.n_vues)
        p_ss = cache_dir / _nom_cache("sphere_specular", "d4", args.n_vues)
        c_sl = charger_cache_npz(p_sl) if p_sl.exists() else None
        c_ss = charger_cache_npz(p_ss) if p_ss.exists() else None

    cal = calibrer_hors_banc(c_rock, cache_sphere_lamb=c_sl, cache_sphere_spec=c_ss, cfg_base=ConfigDiffusion())
    _ecrire_json(out_dir / f"calibration_v{args.n_vues}.json", cal)
    sep = cal.get("spheres_separees") or {}
    print(
        f"[calibrer V={args.n_vues}] c_illum={np.round(cal['c_illum_rig'], 3).tolist()}, "
        f"d_null={cal['d_null_max']:.3f} -> tau_merge={cal['tau_merge']:.3f}, "
        f"sep_sp={sep.get('sep_spheres', 0.0):.3f} ({sep.get('ratio_sep_tau', 0.0):.2f}x, sep={sep.get('separees')}), "
        f"verite={cal['verite_open_count']} ({cal['duree_s']:.1f}s)",
        flush=True,
    )


def cmd_predire(args: argparse.Namespace) -> None:
    cache_dir = Path(args.cache_dir)
    out_dir = Path(args.sortie)
    pred_dir = out_dir / "predictions"
    pred_dir.mkdir(parents=True, exist_ok=True)
    cal = json.loads((out_dir / f"calibration_v{args.n_vues}.json").read_text(encoding="utf-8"))
    c_rig = np.asarray(cal["c_illum_rig"], dtype=np.float32)

    cfg = ConfigDiffusion(
        tau_merge=float(cal["tau_merge"]),
    )

    cibles: list[tuple[str, str, str, str]] = []
    filtre = set(args.scenes) if args.scenes else None
    for jeu, objet, tier in SCENES_BASE:
        if filtre and objet not in filtre:
            continue
        cibles.append((jeu, objet, tier, ""))
    if (not filtre and (cache_dir / _nom_cache("sneakers", "d4", args.n_vues)).exists()) or (
        filtre and "sneakers" in filtre
    ):
        cibles.append(("martine", "sneakers", "d4", ""))
    if (not filtre or "s03_croisement" in filtre) and (
        cache_dir / _nom_cache("s03_croisement", "d8", args.n_vues, suffixe="recol")
    ).exists():
        cibles.append((BANC_DEFAUT, "s03_croisement", "d8", "recol"))

    manifeste: dict[str, Any] = {
        "n_vues": args.n_vues,
        "calibration": {
            "c_illum_rig": cal["c_illum_rig"],
            "d_null_max": cal["d_null_max"],
            "tau_merge": cal["tau_merge"],
            "spheres_separees": cal.get("spheres_separees"),
        },
        "scenes": {},
        "verite_open_count": 0,
    }
    t_all = time.perf_counter()

    with GARDE_VERITE:
        for jeu, objet, tier, suf in cibles:
            verifier_scene_autorisee(objet)
            cle = f"{objet}_{suf}" if suf else objet
            p_cache = cache_dir / _nom_cache(objet, tier, args.n_vues, suffixe=suf)
            if not p_cache.exists():
                continue
            c = charger_cache_npz(p_cache)
            res = resoudre_diffusion_certifiee(c, cfg=cfg, c_illum_prior=c_rig)
            np.savez_compressed(
                pred_dir / f"{cle}_v{args.n_vues}.npz",
                carte_labels=res["carte_labels"],
                confiance=res["confiance"],
                masque=c["masque"],
                labels_surfels=res["labels_surfels"],
            )
            diag = res["diagnostics"]
            manifeste["scenes"][cle] = {
                "jeu": jeu,
                "objet": objet,
                "tier": tier,
                "suffixe": suf,
                "k_pred": res["k_pred"],
                "duree_s": diag["duree_s"],
                "tag_final": diag["tag_final"],
                "n_protos_chroma": diag["n_protos_chroma"],
                "tau_merge": diag["tau_merge"],
                "protos": diag["protos"],
            }
            print(
                f"[predire V={args.n_vues}] {cle:25s} K={res['k_pred']} tag={diag['tag_final']:18s} "
                f"n_chr={diag['n_protos_chroma']} ({diag['duree_s']:.2f}s)",
                flush=True,
            )
        manifeste["verite_open_count"] = GARDE_VERITE.verite_open_count

    manifeste["duree_totale_s"] = float(time.perf_counter() - t_all)
    _ecrire_json(out_dir / f"predictions_v{args.n_vues}.json", manifeste)


def cmd_noter(args: argparse.Namespace) -> None:
    from hybride_unifie.evaluation import charger_gt_pose, evaluer_carte

    out_dir = Path(args.sortie)
    pred_dir = out_dir / "predictions"
    man = json.loads((out_dir / f"predictions_v{args.n_vues}.json").read_text(encoding="utf-8"))

    scores: dict[str, Any] = {}
    multi_ari, multi_miou, multi_msym, multi_f1 = [], [], [], []
    homog_ok = []

    print(f"\n=== RESULTATS hybride_unifie (V={args.n_vues}, sans filtre purete) ===")
    print(f"{'Scene':26s} {'K':>5s} {'ARI':>7s} {'mIoU':>7s} {'mSym':>7s} {'F1_b1':>7s} {'Couv':>6s}  Classes cles")
    print("-" * 92)

    for cle, info in man["scenes"].items():
        objet = info["objet"]
        jeu = info["jeu"]
        tier = info["tier"]
        verifier_scene_autorisee(objet)
        p_npz = pred_dir / f"{cle}_v{args.n_vues}.npz"
        if not p_npz.exists():
            continue
        with np.load(p_npz) as z:
            carte = z["carte_labels"]
            masque = z["masque"]
        gt, meta_gt = charger_gt_pose(jeu, objet, tier=tier, pose=args.pose_cible)
        ev = evaluer_carte(carte, masque, gt, objet=objet)
        ev["materiaux_version"] = meta_gt.get("materiaux_version")
        ev["duree_s"] = info.get("duree_s")
        scores[cle] = ev

        f1_s = f"{ev['f1_b1']:.3f}" if ev["f1_b1"] is not None else "  n/a"
        cles_s = " ".join(f"{k}={v:.3f}" for k, v in ev["classes_cles"].items())
        print(
            f"{cle:26s} {ev['k_pred_total']:>2d}/{ev['k_gt']:<2d} "
            f"{ev['ari']:7.3f} {ev['miou']:7.3f} {ev['msym']:7.3f} {f1_s:>7s} {ev['couverture_gt']:6.3f}  {cles_s}"
        )

        if not info.get("suffixe"):
            if objet in SCENES_MULTI_D8:
                multi_ari.append(ev["ari"])
                multi_miou.append(ev["miou"])
                multi_msym.append(ev["msym"])
                if ev["f1_b1"] is not None:
                    multi_f1.append(ev["f1_b1"])
            elif objet in SCENES_HOMOGENES:
                homog_ok.append(1.0 if ev["k_pred_total"] == 1 else 0.0)

    bilan: dict[str, Any] = {
        "n_vues": args.n_vues,
        "verite_open_count_pred": int(man.get("verite_open_count", -1)),
        "multi_n": len(multi_ari),
        "multi_ari_mean": float(np.mean(multi_ari)) if multi_ari else None,
        "multi_ari_min": float(np.min(multi_ari)) if multi_ari else None,
        "multi_miou_mean": float(np.mean(multi_miou)) if multi_miou else None,
        "multi_msym_mean": float(np.mean(multi_msym)) if multi_msym else None,
        "multi_f1_b1_mean": float(np.mean(multi_f1)) if multi_f1 else None,
        "homog_k1_rate": float(np.mean(homog_ok)) if homog_ok else None,
        "scores": scores,
    }
    if "s03_croisement" in scores and "s03_croisement_recol" in scores:
        d_ari = abs(scores["s03_croisement"]["ari"] - scores["s03_croisement_recol"]["ari"])
        bilan["recoloration_s03"] = {
            "ari_orig": scores["s03_croisement"]["ari"],
            "ari_recol": scores["s03_croisement_recol"]["ari"],
            "delta_ari": float(d_ari),
            "k_orig": scores["s03_croisement"]["k_pred_total"],
            "k_recol": scores["s03_croisement_recol"]["k_pred_total"],
        }
        print(
            f"\n[recoloration s03] ARI orig={scores['s03_croisement']['ari']:.4f} (K={scores['s03_croisement']['k_pred_total']}), "
            f"recol={scores['s03_croisement_recol']['ari']:.4f} (K={scores['s03_croisement_recol']['k_pred_total']}), "
            f"|Delta ARI|={d_ari:.4f}"
        )

    if multi_ari:
        print(
            f"\n[moyenne {len(multi_ari)} multi V={args.n_vues}] ARI={bilan['multi_ari_mean']:.3f} (min={bilan['multi_ari_min']:.3f}) | "
            f"mIoU={bilan['multi_miou_mean']:.3f} | mSym={bilan['multi_msym_mean']:.3f} | "
            f"F1_b1={bilan['multi_f1_b1_mean']:.3f} | Homog K=1={bilan['homog_k1_rate']:.2f}"
        )
    _ecrire_json(out_dir / f"evaluation_v{args.n_vues}.json", bilan)


def cmd_extraire_gnn(args: argparse.Namespace) -> None:
    """Extrait les caches GNN 1,4 mm (d8) et 2,0 mm (spheres/d4) sous GARDE_VERITE (`verite_open_count == 0`)."""
    from hybride_unifie.gnn.geometrie import calibrer_echelle_spheres
    from hybride_unifie.gnn.photometrie import extraire_regions_multi_vues_modes
    from hybride_unifie.gnn.types import ConfigPhotometrie

    cache_dir = Path(args.cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    with GARDE_VERITE:
        f_ech = cache_dir / "echelle_spheres.json"
        if f_ech.is_file():
            echelle_rvb = tuple(float(x) for x in json.loads(f_ech.read_text(encoding="utf-8"))["echelle_rvb"])
        else:
            info = calibrer_echelle_spheres()
            _ecrire_json(f_ech, info)
            echelle_rvb = tuple(float(x) for x in info["echelle_rvb"])

        index: dict[str, Any] = {
            "echelle_rvb": list(echelle_rvb),
            "vues": list(args.vues),
            "modes": list(args.modes),
            "taille_mm_d8": float(args.taille_mm_d8),
            "strategie_vues": args.strategie_vues,
            "fichiers": {},
        }
        toutes = (
            ("spheres", "lambertian", "d4"),
            ("spheres", "specular", "d4"),
            ("martine", "rock", "d8"),
            (BANC_DEFAUT, "s04_facettes", "d8"),
            (BANC_DEFAUT, "s06b_rugosite_variable", "d8"),
            (BANC_DEFAUT, "s01_sphere_coupee", "d8"),
            (BANC_DEFAUT, "s02c_bande", "d8"),
            (BANC_DEFAUT, "s03_croisement", "d8"),
            (BANC_DEFAUT, "s06a_reflets", "d8"),
            (BANC_DEFAUT, "s07_bol", "d8"),
            ("martine", "moka_pot", "d8"),
        )
        for jeu, objet, tier in toutes:
            verifier_scene_autorisee(objet)
            taille_mm = float(args.taille_mm_d8) if tier == "d8" else 2.0
            cfgs: dict[str, ConfigPhotometrie] = {}
            for m in args.modes:
                cfgs[m] = ConfigPhotometrie(taille_region_mm=taille_mm, mode_decoupage=m, echelle_rvb=echelle_rvb)
                if objet == "rock" and 8 in args.vues:
                    cfgs[f"{m}_mr"] = ConfigPhotometrie(
                        taille_region_mm=taille_mm, mode_decoupage=m,
                        echelle_rvb=echelle_rvb, calculer_micro_pentes=True,
                    )
            print(f"[extraire-gnn] {jeu}/{objet} ({tier})", flush=True)
            res = extraire_regions_multi_vues_modes(
                jeu=jeu, objet=objet, vues_liste=list(args.vues), cfgs=cfgs, tier=tier, pose_cible=0, cache_dir=cache_dir,
                poses=_poses_imposees(
                    args, "martine" if jeu == "spheres" else jeu,
                    f"sphere_{objet}" if jeu == "spheres" else objet, tier, max(args.vues),
                ),
            )
            for (v, cle_m), d in res.items():
                h = d.meta["hash_config"]
                index["fichiers"][f"{jeu}__{objet}__{tier}__v{v}__{cle_m}"] = f"regions_{jeu}_{objet}_{tier}_v{v}_{cle_m}_{h}"
        verite_cnt = int(GARDE_VERITE.verite_open_count)

    index["verite_open_count"] = verite_cnt
    index["duree_s"] = round(time.perf_counter() - t0, 2)
    _ecrire_json(cache_dir / "index_caches.json", index)
    if verite_cnt != 0:
        raise RuntimeError(f"Fuite verite/ lors de extraire-gnn : {verite_cnt}")


def _cache_p1(original: dict[str, Any], mode: str, ray_backend: str) -> dict[str, Any]:
    """Repart des EXR avec les réglages de la scène, sans réutiliser les observations E002."""
    meta = original["meta"]
    cache = extraire_cache_scene(
        jeu=meta["jeu"], objet=meta["objet"], tier=meta["tier"], n_vues=meta["n_vues"],
        pose_cible=meta["pose_cible"], taille_surfel_mm=meta["taille_surfel_mm"],
        seuil_saturation=meta["seuil_saturation"], ray_backend=ray_backend, recoloration_exr=mode,
        poses=meta["poses"], strategie_vues=meta.get("strategie_vues", "reparties"),
    )
    cache["meta"] = json.loads(str(cache["meta_json"].item()))
    if cache["meta"]["poses"] != meta["poses"] or not np.array_equal(cache["masque"], original["masque"]):
        raise ValueError("Géométrie P1 différente de la scène originale")
    if not cache["meta"]["recol_delta_rel"] > 0:
        raise ValueError("Transformation P1 sans effet sur la pose cible")
    return cache


def _predire_p1(donnees, cache, resultat, *, mode, modele, cfg_g, device, cfg_m1, prior, ray_backend,
                intermediaires=None, verifier_petits=True):
    """Les trois étages doivent recevoir le même contrôle, y compris les gains du corridor."""
    from hybride_unifie.fusion import (
        absorber_groupes_inverifiables, fusionner_gnn_et_physique, raffiner_corridor_multivues_p1, segmenter_avec_temoins,
    )

    meta = cache["meta"]
    if mode not in MODES_P1 or any(m.get("recoloration_exr") != mode for m in (donnees.meta, meta)):
        raise ValueError("Transformation P1 absente ou incohérente entre GNN et physique")
    if not np.array_equal(donnees.masque, cache["masque"]):
        raise ValueError("Masques P1 incompatibles")
    rg = segmenter_avec_temoins(modele, donnees, cfg_g, cache, cfg_m1, prior, device=device)
    carte, k, _ = fusionner_gnn_et_physique(rg.carte_pixels, rg.n_groupes, cache, resultat, cfg_m1, prior)
    if verifier_petits:
        carte, n_petits = absorber_groupes_inverifiables(carte, cache, cfg_m1, prior)
        k -= n_petits
    if intermediaires is not None:
        intermediaires.update(gnn=rg.carte_pixels, fusion=carte)
    pred = raffiner_corridor_multivues_p1(
        carte, donnees.masque, meta["jeu"], meta["objet"], meta["tier"], n_vues=meta["n_vues"],
        gains_led=cache["gains_led"] if "gains_led" in cache else donnees.gains_led,
        c_illum=np.asarray(resultat["diagnostics"]["c_illum"], dtype=np.float32),
        cfg=cfg_m1, ray_backend=ray_backend,
        recolor_fn=lambda images, scene, pose: recolorer_exr(images, scene.masque(pose), mode),
        poses=meta.get("poses"),
    )
    return pred, {"type": f"{VERSION_P1}_{mode}", "k_gnn": rg.n_groupes, "k_fus": k,
                  "recol_delta_rel": meta["recol_delta_rel"]}


def verifier_entrees_micro(micro_dir: Path, *, sans_dora: bool = False) -> None:
    """Interdit les omissions de témoins et le repli silencieux de V16 sur V1."""
    noms = ("null_flat_glossy_print", "null_uniform_weave", "null_bicolor_curved_weave",
            "rock_d8_v16", "sneakers_d4_v16")
    erreurs = []
    for nom in noms:
        vues = 16 if nom.endswith("_v16") else 1
        fichiers = [
            (micro_dir / "packs" / f"{nom}.npz", "poses"),
            (micro_dir / "zeroshot_v16" / f"{nom}_dino.npz", f"v{vues}_geomicro_multi"),
        ]
        if not sans_dora:
            fichiers.append((micro_dir / "dora_v16" / f"{nom}_dora_dino.npz", f"v{vues}_geomicro_dora_dino"))
        for chemin, cle in fichiers:
            if not chemin.is_file():
                erreurs.append(str(chemin))
                continue
            with np.load(chemin) as z:
                if cle not in z.files or (cle == "poses" and len(z[cle]) != vues):
                    erreurs.append(f"{chemin} ({cle}, V={vues})")
    if erreurs:
        raise FileNotFoundError("Entrées microrelief absentes ou incompatibles\n" + "\n".join(erreurs))


def cmd_champion(args: argparse.Namespace) -> None:
    """Exécute la chaîne complète et les contrôles P1 sur piles EXR communes."""
    from dataclasses import replace
    import gc
    import torch
    from hybride_unifie.evaluation import charger_gt_pose, evaluer_carte
    from hybride_unifie.fusion import (
        absorber_groupes_inverifiables,
        evaluer_branche_microrelief_unifiee,
        fusionner_gnn_et_physique,
        raffiner_corridor_multivues_p1,
        segmenter_avec_temoins,
    )
    from hybride_unifie.gnn.modele import RegionPhysGNN
    from hybride_unifie.gnn.photometrie import charger_regions_npz, extraire_regions_multi_vues_modes
    from hybride_unifie.gnn.solveur import calibrer_descente, calibrer_seuils_hors_banc, segmenter_regions
    from hybride_unifie.gnn.types import ConfigPhotometrie, ConfigSolveur

    t_all = time.perf_counter()
    cache_m1_dir = Path(args.cache_m1)
    cache_gnn_dir = Path(args.cache_gnn)
    gnn_ckpt = Path(args.gnn_ckpt)
    micro_dir = Path(args.micro_dir)
    if not args.sans_micro:
        verifier_entrees_micro(micro_dir)
    out_dir = Path(args.sortie)
    pred_dir = out_dir / "predictions"
    pred_dir.mkdir(parents=True, exist_ok=True)

    device = torch.device(args.device if (args.device == "cpu" or torch.cuda.is_available()) else "cpu")
    idx_gnn = json.loads((cache_gnn_dir / "index_caches.json").read_text(encoding="utf-8"))
    for mode in args.modes:
        if f"martine__rock__d8__v8__{mode}_mr" not in idx_gnn["fichiers"]:
            raise ValueError(f"Témoin rock_mr manquant pour {mode}. Relancer extraire-gnn.")
    strategie = idx_gnn.get("strategie_vues", "reparties")
    strategies_m1 = set()
    with gnn_ckpt.open("rb") as fichier:
        empreinte = hashlib.file_digest(fichier, "sha256").hexdigest()
    st_ckpt = torch.load(gnn_ckpt, map_location=device, weights_only=True)
    modele_gnn = RegionPhysGNN().to(device)
    modele_gnn.load_state_dict(st_ckpt["model"])
    modele_gnn.eval()

    def _load_gnn(jeu: str, obj: str, tier: str, v: int, mode: str) -> Any:
        verifier_scene_autorisee(obj)
        cle = f"{jeu}__{obj}__{tier}__v{v}__{mode}"
        return charger_regions_npz(cache_gnn_dir / idx_gnn["fichiers"][cle])

    modes_v8 = tuple(args.modes)
    rapport: dict[str, Any] = {
        "protocole_p1": VERSION_P1,
        "gnn_checkpoint": str(gnn_ckpt),
        "gnn_sha256": empreinte,
        "sans_micro": args.sans_micro,
        "gnn_step": int(st_ckpt.get("step", -1)),
        "modes_v8": list(modes_v8),
        "verite_open_count": 0,
        "v8": {},
        "v1": {},
        "microrelief_d4": None,
    }

    # --- PHASE 1 : V = 8 GRAND UNIFIE (calibration + prediction strictement sous GARDE_VERITE) ---
    preds_v8_to_score: list[tuple[str, str, str, str, str, Path, dict[str, Any]]] = []
    cal_m1_v8 = calibrer_hors_banc(
        charger_cache_npz(cache_m1_dir / _nom_cache("rock", "d8", 8)),
        cache_sphere_lamb=charger_cache_npz(cache_m1_dir / _nom_cache("sphere_lambertian", "d4", 8)),
        cache_sphere_spec=charger_cache_npz(cache_m1_dir / _nom_cache("sphere_specular", "d4", 8)),
        cfg_base=ConfigDiffusion(),
    )
    c_rig_v8 = np.asarray(cal_m1_v8["c_illum_rig"], dtype=np.float32)
    cfg_m1_v8 = ConfigDiffusion(
        tau_merge=float(cal_m1_v8["tau_merge"]), tau_ajout=0.0 if args.sans_verification else seuil_ajout(cal_m1_v8),
    )
    _ecrire_json(out_dir / "calibration_m1_v8.json", cal_m1_v8)

    with GARDE_VERITE:
        echelle_rvb = tuple(float(x) for x in idx_gnn["echelle_rvb"])
        taille_d8 = float(idx_gnn.get("taille_mm_d8", 1.4))
        # Pre-calculer les resultats M1 V=8 une seule fois par scene (partages entre geo_albedo et geo)
        m1_v8_cache: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        for jeu, obj, tier in SCENES_BASE:
            verifier_scene_autorisee(obj)
            cm1 = charger_cache_npz(cache_m1_dir / _nom_cache(obj, tier, 8))
            strategies_m1.add(cm1["meta"].get("strategie_vues", "reparties"))
            rm1 = resoudre_diffusion_certifiee(cm1, cfg=cfg_m1_v8, c_illum_prior=c_rig_v8)
            m1_v8_cache[obj] = (cm1, rm1)
        if len(strategies_m1) != 1:
            raise ValueError("Caches physiques produits avec des choix de vues différents")
        rapport["strategie_vues"] = {"reseau": strategie, "physique": strategies_m1.pop()}
        controles = {}
        for mode in MODES_P1:
            cm = _cache_p1(m1_v8_cache["s03_croisement"][0], mode, args.ray_backend)
            rm = resoudre_diffusion_certifiee(cm, cfg=cfg_m1_v8, c_illum_prior=c_rig_v8)
            cfgs = {
                m: ConfigPhotometrie(taille_region_mm=taille_d8, mode_decoupage=m, echelle_rvb=echelle_rvb,
                                    recoloration_mode=f"{VERSION_P1}_{mode}")
                for m in modes_v8
            }
            donnees = extraire_regions_multi_vues_modes(
                jeu=BANC_DEFAUT, objet="s03_croisement", vues_liste=[8], cfgs=cfgs,
                tier="d8", pose_cible=0, cache_dir=cache_gnn_dir,
                poses=None if strategie == "reparties" else choisir_poses(
                    BANC_DEFAUT, "s03_croisement", "d8", 8, strategie=strategie, ray_backend=args.ray_backend)[0],
            )
            controles[mode] = (cm, rm, donnees)

        for m_name in modes_v8:
            cfg0 = ConfigSolveur(poids_varpro=0.0, raffiner_corridor_px=False)
            d_rock = _load_gnn("martine", "rock", "d8", 8, m_name)
            d_sl = _load_gnn("spheres", "lambertian", "d4", 8, m_name)
            d_ss = _load_gnn("spheres", "specular", "d4", 8, m_name)
            cal_g = calibrer_seuils_hors_banc(modele_gnn, d_rock, d_sl, d_ss, cfg_base=cfg0, device=device)
            cfg_g = replace(cfg0, tau_loc=cal_g["tau_loc"], tau_glob=cal_g["tau_glob"])
            if args.descente:
                cal_d = calibrer_descente(
                    modele_gnn, [d_rock, d_sl, d_ss], cfg_g, cal_g["sep_spheres_lamb_spec"], device=device
                )
                cfg_g = replace(cfg_g, seuil_descente=cal_d["seuil_descente"])
                cal_g = {**cal_g, "descente": cal_d}
            rapport["v8"][m_name] = {
                "calibration_gnn": cal_g,
                "calibration_m1": {
                    "tau_merge": cal_m1_v8["tau_merge"],
                    "d_null_max": cal_m1_v8["d_null_max"],
                    "spheres_separees": cal_m1_v8.get("spheres_separees"),
                },
                "scenes": {},
            }
            print(
                f"[champion][V=8][{m_name}] cal GNN tau={cal_g['tau_loc']:.3f} (k_nulls={cal_g['k_nulls']}), "
                f"M1 tau={cal_m1_v8['tau_merge']:.3f}",
                flush=True,
            )

            d_rmr = _load_gnn("martine", "rock", "d8", 8, f"{m_name}_mr")
            cal_rmr = calibrer_seuils_hors_banc(modele_gnn, d_rmr, d_sl, d_ss, cfg_base=cfg0, device=device)
            cfg_rmr = replace(cfg0, tau_loc=cal_rmr["tau_loc"], tau_glob=cal_rmr["tau_glob"])
            rg_rmr = segmenter_regions(modele_gnn, d_rmr, cfg_rmr, device=device)
            p_rmr = pred_dir / f"v8_{m_name}__rock_mr.npz"
            np.savez_compressed(p_rmr, carte_labels=rg_rmr.carte_pixels, masque=d_rmr.masque)
            preds_v8_to_score.append((m_name, "rock_mr", "martine", "rock", "d8", p_rmr, {"k_gnn": rg_rmr.n_groupes, "ajouts_phys": []}))
            del d_rock, d_sl, d_ss
            gc.collect()

            for jeu, obj, tier in SCENES_BASE:
                g_jeu, g_obj = ("spheres", obj.split("_", 1)[1]) if obj.startswith("sphere_") else (jeu, obj)
                t_s = time.perf_counter()
                d_obj = _load_gnn(g_jeu, g_obj, tier, 8, m_name)
                cm1, rm1 = m1_v8_cache[obj]
                rg = segmenter_avec_temoins(modele_gnn, d_obj, cfg_g, cm1, cfg_m1_v8, c_rig_v8, device=device)
                cf, kf, ajouts = fusionner_gnn_et_physique(rg.carte_pixels, rg.n_groupes, cm1, rm1, cfg_m1_v8, c_rig_v8)
                n_petits = 0
                if not args.sans_verification:
                    cf, n_petits = absorber_groupes_inverifiables(cf, cm1, cfg_m1_v8, c_rig_v8)
                    kf -= n_petits
                g_led = cm1["gains_led"] if "gains_led" in cm1 else d_obj.gains_led
                c_il = np.asarray(rm1["diagnostics"]["c_illum"], dtype=np.float32)
                masque = d_obj.masque.copy()
                del d_obj
                gc.collect()
                cr = raffiner_corridor_multivues_p1(
                    cf,
                    masque,
                    jeu,
                    obj,
                    tier,
                    n_vues=8,
                    gains_led=g_led,
                    c_illum=c_il,
                    cfg=cfg_m1_v8,
                    ray_backend=args.ray_backend,
                    poses=cm1["meta"]["poses"],
                )
                dt_s = round(time.perf_counter() - t_s, 2)
                p_npz = pred_dir / f"v8_{m_name}__{obj}.npz"
                np.savez_compressed(p_npz, carte_labels=cr, masque=masque, gnn=rg.carte_pixels, fusion=cf)
                preds_v8_to_score.append(
                    (m_name, obj, jeu, obj, tier, p_npz, {"k_gnn": rg.n_groupes, "coupes": rg.meta["coupes_descente"], "petits_absorbes": n_petits, "k_fus": kf, "ajouts_phys": ajouts, "duree_s": dt_s})
                )
                print(f"  [V=8][{m_name:10s}] {obj:24s} K_g={rg.n_groupes} -> K={kf} ajouts={len(ajouts)} ({dt_s:.1f}s)", flush=True)

                if obj == "s03_croisement":
                    for mode, (cm, rm, donnees) in controles.items():
                        d = donnees[8, m_name]
                        etapes = {}
                        pred, info = _predire_p1(
                            d, cm, rm, mode=mode, modele=modele_gnn, cfg_g=cfg_g, device=device,
                            cfg_m1=cfg_m1_v8, prior=c_rig_v8, ray_backend=args.ray_backend,
                            intermediaires=etapes, verifier_petits=not args.sans_verification,
                        )
                        cle = f"s03_recol_{mode}"
                        chemin = pred_dir / f"v8_{m_name}__{cle}.npz"
                        np.savez_compressed(chemin, carte_labels=pred, masque=d.masque, **etapes)
                        preds_v8_to_score.append((m_name, cle, jeu, obj, tier, chemin, info))
        verite_v8 = int(GARDE_VERITE.verite_open_count)

    del m1_v8_cache, controles, cm, rm, donnees, d
    gc.collect()

    # --- PHASE 2 : V = 1 DIFFUSION HARMONIQUE DE DIRICHLET CERTIFIEE (bande aveugle gamma == 0) ---
    cal_m1_v1 = calibrer_hors_banc(
        charger_cache_npz(cache_m1_dir / _nom_cache("rock", "d8", 1)),
        cache_sphere_lamb=charger_cache_npz(cache_m1_dir / _nom_cache("sphere_lambertian", "d4", 1)),
        cache_sphere_spec=charger_cache_npz(cache_m1_dir / _nom_cache("sphere_specular", "d4", 1)),
        cfg_base=ConfigDiffusion(),
    )
    c_rig_v1 = np.asarray(cal_m1_v1["c_illum_rig"], dtype=np.float32)
    cfg_m1_v1 = ConfigDiffusion(tau_merge=float(cal_m1_v1["tau_merge"]))
    _ecrire_json(out_dir / "calibration_m1_v1.json", cal_m1_v1)

    preds_v1_to_score: list[tuple[str, str, str, str, Path, dict[str, Any]]] = []
    with GARDE_VERITE:
        for jeu, obj, tier in SCENES_BASE:
            verifier_scene_autorisee(obj)
            cm1 = charger_cache_npz(cache_m1_dir / _nom_cache(obj, tier, 1))
            rm1 = resoudre_diffusion_certifiee(cm1, cfg=cfg_m1_v1, c_illum_prior=c_rig_v1)
            p_npz = pred_dir / f"v1__{obj}.npz"
            np.savez_compressed(p_npz, carte_labels=rm1["carte_labels"], masque=cm1["masque"])
            preds_v1_to_score.append((obj, jeu, obj, tier, p_npz, rm1["diagnostics"]))
            if obj == "s03_croisement":
                for mode in MODES_P1:
                    cache = _cache_p1(cm1, mode, args.ray_backend)
                    res = resoudre_diffusion_certifiee(cache, cfg=cfg_m1_v1, c_illum_prior=c_rig_v1)
                    cle = f"s03_recol_{mode}"
                    chemin = pred_dir / f"v1__{cle}.npz"
                    np.savez_compressed(chemin, carte_labels=res["carte_labels"], masque=cache["masque"])
                    preds_v1_to_score.append((cle, jeu, obj, tier, chemin, res["diagnostics"]))
        verite_v1 = int(GARDE_VERITE.verite_open_count)

    # --- PHASE 3 : BRANCHE MICRO-RELIEF `sneakers` d4 + `rock_d8_v16` OOS + 3 TEMOINS P1 LONO ---
    verite_micro = 0
    if not args.sans_micro:
        print("\n[champion] Phase 3 : branche micro-relief (`sneakers` d4 + `rock_d8_v16` OOS + 3 nulls LONO)...", flush=True)
        rep_micro = evaluer_branche_microrelief_unifiee(
            micro_dir=micro_dir,
            out_dir=pred_dir / "microrelief",
            modes=modes_v8,
            phot_cache_dir=args.cache_phot_local,
        )
        verite_micro = int(rep_micro["verite_open_count"])
        rapport["microrelief_d4"] = rep_micro

    verite_tot = verite_v8 + verite_v1 + verite_micro
    rapport["verite_open_count"] = verite_tot
    if verite_tot != 0:
        raise RuntimeError(f"Fuite verite/ detectee pendant champion : {verite_tot}")

    # --- PHASE 4 : NOTATION EXACTE HORS GARDE_VERITE (`donnees.evaluation`, `gt_annote`, sans `purete`) ---
    gt_cache: dict[tuple[str, str, str], tuple[np.ndarray, dict[str, Any]]] = {}

    def _get_gt(jeu: str, obj: str, tier: str) -> tuple[np.ndarray, dict[str, Any]]:
        if (jeu, obj, tier) not in gt_cache:
            gt_cache[(jeu, obj, tier)] = charger_gt_pose(jeu, obj, tier=tier, pose=0)
        return gt_cache[(jeu, obj, tier)]

    print("\n=== BILAN CHAMPION GRAND UNIFIE V=8 ===")
    from donnees.evaluation import ari

    def accord_original(prefixe: str, carte: np.ndarray, masque: np.ndarray) -> float:
        with np.load(pred_dir / f"{prefixe}__s03_croisement.npz") as original:
            if not np.array_equal(masque, original["masque"]):
                raise ValueError("Masque modifié par la recoloration")
            return float(ari(original["carte_labels"][masque], carte[masque]))

    for m_name, cle, jeu, real_obj, tier, p_npz, meta_p in preds_v8_to_score:
        with np.load(p_npz) as z:
            carte = z["carte_labels"]
            masque = z["masque"].astype(bool)
        if real_obj.startswith("sphere_"):
            k_sp = int(len(np.unique(carte[masque & (carte >= 0)])))
            rapport["v8"][m_name]["scenes"][cle] = {"k_pred_total": k_sp, "k_gt": 1, "couverture_gt": 1.0, "n_gt_hors_masque": 0, **meta_p}
            continue
        gt, meta_gt = _get_gt(jeu, real_obj, tier)
        ev = evaluer_carte(carte, masque, gt, objet=real_obj)
        ev["materiaux_version"] = meta_gt.get("materiaux_version")
        ev.update(meta_p)
        if cle.startswith("s03_recol_"):
            ev["ari_avec_original"] = accord_original(f"v8_{m_name}", carte, masque)
        rapport["v8"][m_name]["scenes"][cle] = ev

    for m_name in modes_v8:
        sc_m = rapport["v8"][m_name]["scenes"]
        aris = [sc_m[s]["ari"] for s in sorted(SCENES_MULTI_D8)]
        mious = [sc_m[s]["miou"] for s in sorted(SCENES_MULTI_D8)]
        msyms = [sc_m[s]["msym"] for s in sorted(SCENES_MULTI_D8)]
        f1s = [sc_m[s]["f1_b1"] for s in sorted(SCENES_MULTI_D8) if sc_m[s]["f1_b1"] is not None]
        hom_names = [h for h in ("rock", "rock_mr", "sphere_lambertian", "sphere_specular", "s04_facettes", "s06b_rugosite_variable") if h in sc_m]
        hom_ok = sum(1 for h in hom_names if sc_m[h]["k_pred_total"] == 1)
        a_s03 = sc_m["s03_croisement"]["ari"]
        recol_chk = {}
        for rk in ("s03_recol_iso", "s03_recol_gains", "s03_recol_noniso3x"):
            if rk in sc_m:
                recol_chk[rk] = {
                    "ari": round(sc_m[rk]["ari"], 4),
                    "abs_delta_ari": round(abs(sc_m[rk]["ari"] - a_s03), 4),
                    "ari_avec_original": round(sc_m[rk]["ari_avec_original"], 4),
                    "k_pred": sc_m[rk]["k_pred_total"],
                }
        syn = {
            "ari_mean_6": round(float(np.mean(aris)), 4),
            "ari_min_6": round(float(np.min(aris)), 4),
            "miou_mean_6": round(float(np.mean(mious)), 4),
            "msym_mean_6": round(float(np.mean(msyms)), 4),
            "f1_b1_mean_6": round(float(np.mean(f1s)), 4),
            "exact_k_6": sum(1 for s in SCENES_MULTI_D8 if sc_m[s]["k_pred_total"] == sc_m[s]["k_gt"]),
            "homog_k1": f"{hom_ok}/{len(hom_names)}",
            "couverture_gt_min": float(min(v["couverture_gt"] for v in sc_m.values())),
            "n_gt_hors_masque_max": int(max(v["n_gt_hors_masque"] for v in sc_m.values())),
            "recoloration_s03": recol_chk,
        }
        rapport["v8"][m_name]["synthese"] = syn
        print(
            f"[V=8][{m_name:10s}] ARI6={syn['ari_mean_6']:.4f} (min={syn['ari_min_6']:.4f}) "
            f"mIoU6={syn['miou_mean_6']:.4f} mSym6={syn['msym_mean_6']:.4f} F1b1={syn['f1_b1_mean_6']:.4f} "
            f"exactK={syn['exact_k_6']}/6 Homog={syn['homog_k1']} | recol={recol_chk}",
            flush=True,
        )
        for s in sorted(SCENES_MULTI_D8):
            e = sc_m[s]
            cs = " ".join(f"{k}={v:.3f}" for k, v in e["classes_cles"].items())
            f1_s = f"{e['f1_b1']:.4f}" if e["f1_b1"] is not None else "   n/a"
            print(f"    {s:20s}: K={e['k_pred_total']}/{e['k_gt']} ARI={e['ari']:.4f} mIoU={e['miou']:.4f} mSym={e['msym']:.4f} F1b1={f1_s}  {cs}", flush=True)

    # Notation V=1
    print("\n=== BILAN CHAMPION GRAND UNIFIE V=1 ===")
    sc_v1: dict[str, Any] = {}
    for cle, jeu, real_obj, tier, p_npz, diag in preds_v1_to_score:
        with np.load(p_npz) as z:
            carte = z["carte_labels"]
            masque = z["masque"].astype(bool)
        if real_obj.startswith("sphere_"):
            k_sp = int(len(np.unique(carte[masque & (carte >= 0)])))
            sc_v1[cle] = {"k_pred_total": k_sp, "k_gt": 1, "couverture_gt": 1.0, "n_gt_hors_masque": 0}
            continue
        gt, meta_gt = _get_gt(jeu, real_obj, tier)
        ev = evaluer_carte(carte, masque, gt, objet=real_obj)
        ev["materiaux_version"] = meta_gt.get("materiaux_version")
        if cle.startswith("s03_recol_"):
            ev["ari_avec_original"] = accord_original("v1", carte, masque)
        sc_v1[cle] = ev
    aris1 = [sc_v1[s]["ari"] for s in sorted(SCENES_MULTI_D8)]
    msyms1 = [sc_v1[s]["msym"] for s in sorted(SCENES_MULTI_D8)]
    mious1 = [sc_v1[s]["miou"] for s in sorted(SCENES_MULTI_D8)]
    hom1_names = ("rock", "sphere_lambertian", "sphere_specular", "s04_facettes", "s06b_rugosite_variable")
    hom1_ok = sum(1 for h in hom1_names if sc_v1[h]["k_pred_total"] == 1)
    syn_v1 = {
        "ari_mean_6": round(float(np.mean(aris1)), 4),
        "miou_mean_6": round(float(np.mean(mious1)), 4),
        "msym_mean_6": round(float(np.mean(msyms1)), 4),
        "moka_pot_ari": round(sc_v1["moka_pot"]["ari"], 4),
        "moka_pot_k": sc_v1["moka_pot"]["k_pred_total"],
        "s01_ari": round(sc_v1["s01_sphere_coupee"]["ari"], 4),
        "homog_k1": f"{hom1_ok}/{len(hom1_names)}",
        "s03_iso_delta_ari": round(abs(sc_v1["s03_recol_iso"]["ari"] - sc_v1["s03_croisement"]["ari"]), 4),
        "s03_gains_delta_ari": round(abs(sc_v1["s03_recol_gains"]["ari"] - sc_v1["s03_croisement"]["ari"]), 4),
        "s03_noniso3x_delta_ari": round(abs(sc_v1["s03_recol_noniso3x"]["ari"] - sc_v1["s03_croisement"]["ari"]), 4),
        "couverture_gt_min": float(min(v["couverture_gt"] for v in sc_v1.values())),
        "n_gt_hors_masque_max": int(max(v["n_gt_hors_masque"] for v in sc_v1.values())),
    }
    rapport["v1"] = {"calibration_m1": cal_m1_v1, "synthese": syn_v1, "scenes": sc_v1}
    print(
        f"[V=1] ARI6={syn_v1['ari_mean_6']:.4f} mIoU6={syn_v1['miou_mean_6']:.4f} mSym6={syn_v1['msym_mean_6']:.4f} | "
        f"moka={syn_v1['moka_pot_ari']:.4f} (K={syn_v1['moka_pot_k']}/3) s01={syn_v1['s01_ari']:.4f} "
        f"Homog={syn_v1['homog_k1']} | s03 dARI iso={syn_v1['s03_iso_delta_ari']:.4f} noniso3x={syn_v1['s03_noniso3x_delta_ari']:.4f}",
        flush=True,
    )

    if rapport["microrelief_d4"] is not None:
        rm = rapport["microrelief_d4"]
        print("\n=== BILAN BRANCHE MICRO-RELIEF `sneakers` d4 ===", flush=True)
        print(f"  LONO 3 nulls P1: {rm['lono_synthetic_nulls']}", flush=True)
        for m_name, sc_d in rm["by_mode"].items():
            for cle, val in sc_d.items():
                mt = val["metrics"]
                print(
                    f"  [{m_name:10s}] {cle:14s}: K={mt['k_pred_total']:2d}/{mt['k_gt']:2d} "
                    f"ARI={mt['ari']:.4f} mIoU={mt['miou']:.4f} mSym={mt['miou_sym']:.4f} "
                    f"F1b1={mt['f1_b1']['f1']} cov_gt={mt['coverage_gt']:.4f} "
                    f"n_eval={mt['n_eval_pixels']} n255_excl={mt['n_excluded_255']}",
                    flush=True,
                )

    rapport["duree_totale_s"] = round(time.perf_counter() - t_all, 2)
    _ecrire_json(out_dir / "rapport_champion.json", rapport)
    print(f"\n[champion] Termine en {rapport['duree_totale_s']}s -> {out_dir / 'rapport_champion.json'} (verite_open_count={verite_tot})", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="hybride_unifie CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ext = sub.add_parser("extraire")
    p_ext.add_argument("--cache-dir", default="runs/cache")
    p_ext.add_argument("--n-vues", type=int, default=8)
    p_ext.add_argument("--pose-cible", type=int, default=0)
    p_ext.add_argument("--taille-mm", type=float, default=1.6)
    p_ext.add_argument("--ray-backend", default="auto", choices=("auto", "embree", "gpu", "cpu"))
    p_ext.add_argument("--scenes", nargs="*")
    p_ext.add_argument("--avec-recoloration", action="store_true", default=True)
    p_ext.add_argument("--avec-sneakers", action="store_true")
    p_ext.add_argument("--force", action="store_true")
    p_ext.add_argument("--strategie-vues", choices=STRATEGIES, default="reparties")

    p_eg = sub.add_parser("extraire-gnn")
    p_eg.add_argument("--cache-dir", default="runs/gnn_caches_d8_v4")
    p_eg.add_argument("--vues", type=int, nargs="+", default=[8, 1])
    p_eg.add_argument("--modes", nargs="+", default=["geo_albedo", "geo"])
    p_eg.add_argument("--taille-mm-d8", type=float, default=1.4)
    p_eg.add_argument("--strategie-vues", choices=STRATEGIES, default="reparties")

    p_cal = sub.add_parser("calibrer")
    p_cal.add_argument("--cache-dir", default="runs/cache")
    p_cal.add_argument("--sortie", default="runs/m1")
    p_cal.add_argument("--n-vues", type=int, default=8)

    p_pred = sub.add_parser("predire")
    p_pred.add_argument("--cache-dir", default="runs/cache")
    p_pred.add_argument("--sortie", default="runs/m1")
    p_pred.add_argument("--n-vues", type=int, default=8)
    p_pred.add_argument("--scenes", nargs="*")

    p_not = sub.add_parser("noter")
    p_not.add_argument("--sortie", default="runs/m1")
    p_not.add_argument("--n-vues", type=int, default=8)
    p_not.add_argument("--pose-cible", type=int, default=0)

    p_tout = sub.add_parser("tout")
    p_tout.add_argument("--cache-dir", default="runs/cache")
    p_tout.add_argument("--sortie", default="runs/m1")
    p_tout.add_argument("--vues", type=int, nargs="+", default=[8, 1])
    p_tout.add_argument("--pose-cible", type=int, default=0)
    p_tout.add_argument("--scenes", nargs="*")

    p_ch = sub.add_parser("champion", help="Chaine complete Champion Grand Unifie (V=8 + V=1 + P1 + sneakers d4)")
    p_ch.add_argument("--cache-m1", default="runs/cache")
    p_ch.add_argument("--cache-gnn", default="runs/gnn_caches_d8_v4")
    p_ch.add_argument("--gnn-ckpt", default="runs/gnn_v45/best.pt")
    p_ch.add_argument("--micro-dir", default="runs/micro_v16")
    p_ch.add_argument("--cache-phot-local", type=Path, help="Cache photométrique de confiance généré localement")
    p_ch.add_argument("--sortie", default="runs/e002_champion")
    p_ch.add_argument("--modes", nargs="+", default=["geo_albedo", "geo"])
    p_ch.add_argument("--device", default="cpu")
    p_ch.add_argument("--ray-backend", default="auto", choices=("auto", "embree", "gpu", "cpu"))
    p_ch.add_argument("--sans-micro", action="store_true")
    p_ch.add_argument("--descente", action="store_true", help="Essai E011, coupe vérifiée après RAG-1")
    p_ch.add_argument("--sans-verification", action="store_true", help="Fusion d'E004, sans les contrôles d'E012")

    p_micro = sub.add_parser("micro", help="Évaluer séparément le microrelief V16")
    p_micro.add_argument("--micro-dir", type=Path, default=Path("runs/micro_v16"))
    p_micro.add_argument("--cache-phot-local", type=Path, help="Cache photométrique de confiance généré localement")
    p_micro.add_argument("--sortie", type=Path, required=True)
    p_micro.add_argument("--sans-dora", action="store_true", help="Ablation DINOv2 sans adaptation DoRA")

    args = ap.parse_args()
    if args.cmd == "extraire":
        cmd_extraire(args)
    elif args.cmd == "extraire-gnn":
        cmd_extraire_gnn(args)
    elif args.cmd == "calibrer":
        cmd_calibrer(args)
    elif args.cmd == "predire":
        cmd_predire(args)
    elif args.cmd == "noter":
        cmd_noter(args)
    elif args.cmd == "tout":
        for v in args.vues:
            a_v = argparse.Namespace(**{**vars(args), "n_vues": v})
            cmd_calibrer(a_v)
            cmd_predire(a_v)
            cmd_noter(a_v)
    elif args.cmd == "champion":
        cmd_champion(args)
    elif args.cmd == "micro":
        from hybride_unifie.fusion import evaluer_branche_microrelief_unifiee

        verifier_entrees_micro(args.micro_dir, sans_dora=args.sans_dora)
        rapport = evaluer_branche_microrelief_unifiee(
            args.micro_dir, args.sortie, sans_dora=args.sans_dora, phot_cache_dir=args.cache_phot_local,
        )
        _ecrire_json(args.sortie / "rapport_micro.json", rapport)


if __name__ == "__main__":
    main()
