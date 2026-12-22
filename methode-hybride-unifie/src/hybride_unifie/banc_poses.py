"""Banc V8 par scène et par pose cible, pour juger la chaîne ailleurs que sur la pose 0.

`calibrer` (rock et sphères), `predire` (parallélisable par scène), `noter` (seule lecture de la vérité).
Avec au moins trois poses cibles, `hybride_unifie.decision_3d` réunit ensuite les cartes en un seul partage par objet.
"""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import time

import numpy as np

from hybride_unifie.cache import BANC_DEFAUT, charger_cache_npz, extraire_cache_scene
from hybride_unifie.calibration import calibrer_hors_banc, seuil_ajout
from hybride_unifie.cli import SCENES_BASE, _ecrire_json
from hybride_unifie.diffusion import ConfigDiffusion, resoudre_diffusion_certifiee
from hybride_unifie.garde import GARDE_VERITE, verifier_scene_autorisee

N_VUES = 8
REFERENCES = ("rock", "sphere_lambertian", "sphere_specular")
_CONNUES = {objet: (jeu, tier) for jeu, objet, tier in SCENES_BASE} | {"sneakers": ("martine", "d4")}


def _jeu_tier(objet: str) -> tuple[str, str]:
    return _CONNUES.get(objet, (BANC_DEFAUT, "d8"))


def _regions(cache: Path, objet: str, mode: str, echelle, pose: int = 0, micro: bool = False, source=None, poses=None,
             recol: str | None = None):
    from hybride_unifie.gnn.photometrie import extraire_regions_multi_vues_modes
    from hybride_unifie.gnn.types import ConfigPhotometrie
    from hybride_unifie.recoloration import VERSION_P1

    jeu, tier = source or _jeu_tier(objet)
    if objet.startswith("sphere_"):
        # Les sphères sont lisses, elles gardent leurs mesures ordinaires comme dans `champion`.
        jeu, objet, micro = "spheres", objet.split("_", 1)[1], False
    cfg = ConfigPhotometrie(taille_region_mm=1.4 if tier == "d8" else 2.0, mode_decoupage=mode, echelle_rvb=echelle,
                            calculer_micro_pentes=micro,
                            recoloration_mode=f"{VERSION_P1}_{recol}" if recol else "defaut")
    cle = (f"{mode}_mr" if micro else mode) + (f"_{recol}" if recol else "")
    return extraire_regions_multi_vues_modes(
        jeu, objet, [N_VUES], {cle: cfg}, tier=tier, pose_cible=pose, cache_dir=cache / "gnn", poses=poses,
    )[N_VUES, cle]


def _surfels(cache: Path, objet: str, pose: int = 0, source=None, poses=None, recol: str | None = None) -> dict:
    jeu, tier = source or _jeu_tier(objet)
    chemin = cache / "m1" / f"{objet}_{tier}_v{N_VUES}{f'_p{pose}' if pose else ''}{f'_{recol}' if recol else ''}.npz"
    if not chemin.exists():
        extraire_cache_scene(jeu, objet, tier, n_vues=N_VUES, pose_cible=pose, sortie_npz=chemin, poses=poses,
                             recoloration_exr=recol)
    c = charger_cache_npz(chemin)
    if poses is not None and c["meta"]["poses"] != poses:
        raise ValueError(f"Cache {chemin} produit avec d'autres poses")
    return c


def _modele(chemin: Path):
    import torch

    from hybride_unifie.gnn.modele import RegionPhysGNN

    modele = RegionPhysGNN()
    modele.load_state_dict(torch.load(chemin, map_location="cpu", weights_only=True)["model"])
    return modele.eval()


def calibrer(args) -> None:
    from hybride_unifie.gnn.solveur import calibrer_seuils_hors_banc
    from hybride_unifie.gnn.types import ConfigSolveur

    echelle = tuple(json.loads(args.echelle.read_text(encoding="utf-8"))["echelle_rvb"])
    with GARDE_VERITE:
        gnn = calibrer_seuils_hors_banc(
            _modele(args.poids), *(_regions(args.cache, o, args.mode, echelle, micro=args.micro_pentes) for o in REFERENCES),
            cfg_base=ConfigSolveur(poids_varpro=0.0, raffiner_corridor_px=False,
                                   part_min_vue=args.part_min_vue),
        )
        m1 = calibrer_hors_banc(*(_surfels(args.cache, o) for o in REFERENCES), cfg_base=ConfigDiffusion())
    _ecrire_json(args.sortie / "calibration.json", {"mode": args.mode, "micro_pentes": args.micro_pentes,
                                                   "part_min_vue": args.part_min_vue, "echelle_rvb": echelle, "gnn": gnn, "m1": m1})
    print("tau réseau", gnn["tau_loc"], "tau physique", m1["tau_merge"], "tau ajout", seuil_ajout(m1), flush=True)


def predire(args) -> None:
    import torch

    from hybride_unifie.fusion import fusionner_gnn_et_physique, raffiner_corridor_multivues_p1
    from hybride_unifie.gnn.solveur import segmenter_regions
    from hybride_unifie.gnn.types import ConfigSolveur
    from hybride_unifie.recoloration import recolorer_exr

    torch.set_num_threads(args.fils)
    cal = json.loads((args.sortie / "calibration.json").read_text(encoding="utf-8"))
    if cal["mode"] != args.mode or cal.get("micro_pentes", False) != args.micro_pentes:
        raise ValueError("Calibration faite pour un autre réglage")
    echelle = tuple(cal["echelle_rvb"])
    if cal.get("part_min_vue", 0.0) != args.part_min_vue:
        raise ValueError("Calibration faite avec un autre rattrapage")
    cfg_g = replace(ConfigSolveur(poids_varpro=0.0, raffiner_corridor_px=False, part_min_vue=args.part_min_vue),
                    tau_loc=cal["gnn"]["tau_loc"], tau_glob=cal["gnn"]["tau_glob"])
    cfg_m = ConfigDiffusion(tau_merge=float(cal["m1"]["tau_merge"]),
                            tau_ajout=0.0 if args.fusion_e004 else seuil_ajout(cal["m1"]))
    prior = np.asarray(cal["m1"]["c_illum_rig"], dtype=np.float32)
    modele = _modele(args.poids)
    for objet in args.scenes:
        verifier_scene_autorisee(objet)
        jeu, tier = source = (args.jeu, args.tier) if args.jeu else _jeu_tier(objet)
        for pose in args.poses_cibles:
            t0 = time.perf_counter()
            poses = [pose, *(p for p in args.poses_disponibles if p != pose)][:N_VUES] if args.poses_disponibles else None
            with GARDE_VERITE:
                d = _regions(args.cache, objet, args.mode, echelle, pose, args.micro_pentes, source, poses,
                             args.recoloration)
                cm = _surfels(args.cache, objet, pose, source, poses, args.recoloration)
                rm = resoudre_diffusion_certifiee(cm, cfg=cfg_m, c_illum_prior=prior)
                rg = segmenter_regions(modele, d, cfg_g)
                fusion, k, ajouts = fusionner_gnn_et_physique(rg.carte_pixels, rg.n_groupes, cm, rm, cfg_m, prior)
                carte = raffiner_corridor_multivues_p1(
                    fusion, d.masque, jeu, objet, tier, n_vues=N_VUES, gains_led=cm["gains_led"],
                    c_illum=np.asarray(rm["diagnostics"]["c_illum"], dtype=np.float32), cfg=cfg_m, pose_cible=pose,
                    poses=poses,
                    recolor_fn=(lambda images, scene, q: recolorer_exr(images, scene.masque(q), args.recoloration))
                    if args.recoloration else None,
                )
                if GARDE_VERITE.verite_open_count:
                    raise RuntimeError("Lecture de vérité pendant la prédiction")
            np.savez_compressed(args.sortie / f"{objet}__p{pose}.npz", carte=carte, gnn=rg.carte_pixels,
                                fusion=fusion, physique=rm["carte_labels"], masque=d.masque, source=np.array(source))
            print(f"{objet} p{pose} K={k} ajouts={len(ajouts)} {time.perf_counter() - t0:.0f}s", flush=True)


def noter(args) -> None:
    from hybride_unifie.evaluation import charger_gt_pose, evaluer_carte

    scores = {}
    for f in sorted(args.sortie.glob("*__p*.npz")):
        objet, pose = f.stem.split("__p")
        jeu, tier = _jeu_tier(objet)
        with np.load(f) as z:
            cartes = {e: z[e] for e in ("gnn", "physique", "fusion", "carte")}
            masque = z["masque"].astype(bool)
            if "source" in z:
                jeu, tier = (str(x) for x in z["source"])
        if objet.startswith("sphere_"):
            scores[f.stem] = {e: {"k_pred_total": int(np.unique(c[masque]).size), "k_gt": 1} for e, c in cartes.items()}
            continue
        try:
            gt, _ = charger_gt_pose(jeu, objet, tier=tier, pose=int(pose))
        except FileNotFoundError:
            print(f"{f.stem} non noté, vérité absente pour cette pose")
            continue
        scores[f.stem] = {e: evaluer_carte(c, masque, gt, objet=objet) for e, c in cartes.items()}
    multi = [s for s in scores.values() if s["carte"]["k_gt"] > 1]
    temoins = [s["carte"]["k_pred_total"] == 1 for s in scores.values() if s["carte"]["k_gt"] == 1]
    synthese = {"n": len(multi), "temoins_k1": f"{sum(temoins)}/{len(temoins)}"}
    for e in ("gnn", "physique", "fusion", "carte"):
        synthese[e] = {m: round(float(np.mean([s[e][m] or 0.0 for s in multi])), 4) for m in ("ari", "msym", "f1_b1")}
        synthese[e]["k_exacts"] = sum(s[e]["k_pred_total"] == s[e]["k_gt"] for s in multi)
    _ecrire_json(args.sortie / "rapport.json", {"synthese": synthese, "scenes": scores})
    for cle, s in scores.items():
        c = s["carte"]
        detail = " ".join(f"{m}={c[m]:.4f}" for m in ("ari", "msym", "f1_b1") if c.get(m) is not None)
        print(f"{cle:32s} K={c['k_pred_total']}/{c['k_gt']} {detail}")
    print(json.dumps(synthese, ensure_ascii=False))


def main() -> None:
    global N_VUES
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("etape", choices=("calibrer", "predire", "noter"))
    p.add_argument("--mode", choices=("geo_albedo", "geo"), default="geo_albedo")
    p.add_argument("--cache", type=Path, default=Path("runs/banc_poses/cache"))
    p.add_argument("--sortie", type=Path, required=True)
    p.add_argument("--echelle", type=Path, default=Path("runs/E004/gnn/echelle_spheres.json"))
    p.add_argument("--poids", type=Path, default=Path("runs/gnn_v45/best.pt"))
    p.add_argument("--scenes", nargs="+", default=[])
    p.add_argument("--poses-cibles", type=int, nargs="+", default=[0])
    p.add_argument("--jeu", help="Dossier de scènes sous MATERIALS_SEG_DATA, si différent du banc habituel")
    p.add_argument("--tier", default="d4", help="Résolution lue dans `--jeu`")
    p.add_argument("--poses-disponibles", type=int, nargs="+", help="Poses rendues, si toutes ne le sont pas")
    p.add_argument("--micro-pentes", action="store_true", help="Donner le relief fin au réseau (E013)")
    p.add_argument("--recoloration", choices=("iso", "gains", "noniso3x"),
                   help="Contrôle P1 sur les images, identique pour les trois étages")
    p.add_argument("--fusion-e004", action="store_true", help="Sans la preuve exigée des groupes ajoutés (E012)")
    p.add_argument("--part-min-vue", type=float, default=0.0,
                   help="Rattraper les groupes voisins coupés par des angles vus par une part moindre du groupe (E018 : 0.25)")
    p.add_argument("--fils", type=int, default=4)
    p.add_argument("--n-vues", type=int, default=N_VUES, help="Images lues par pose cible et par étage")
    args = p.parse_args()
    N_VUES = args.n_vues
    args.sortie.mkdir(parents=True, exist_ok=True)
    {"calibrer": calibrer, "predire": predire, "noter": noter}[args.etape](args)


if __name__ == "__main__":
    main()
