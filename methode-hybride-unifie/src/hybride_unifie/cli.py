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
import json
import os
from pathlib import Path
import time
from typing import Any

import numpy as np

from hybride_unifie.cache import BANC_DEFAUT, charger_cache_npz, extraire_cache_scene
from hybride_unifie.calibration import calibrer_hors_banc
from hybride_unifie.diffusion import ConfigDiffusion, resoudre_diffusion_certifiee
from hybride_unifie.garde import GARDE_VERITE, verifier_scene_autorisee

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
        c = extraire_cache_scene(
            jeu=jeu,
            objet=objet,
            tier=tier,
            n_vues=args.n_vues,
            pose_cible=args.pose_cible,
            taille_surfel_mm=args.taille_mm,
            ray_backend=args.ray_backend,
            sortie_npz=out_p,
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

    args = ap.parse_args()
    if args.cmd == "extraire":
        cmd_extraire(args)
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


if __name__ == "__main__":
    main()
