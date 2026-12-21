"""Banc d'essai V8 par scène, pour comparer deux choix de vues à chaîne et calibration identiques.

Étapes : `calibrer` (rock et sphères), `predire` (parallélisable par scène), `noter` (seule lecture de la vérité).
"""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import time

import numpy as np

from hybride_unifie.cache import charger_cache_npz, extraire_cache_scene
from hybride_unifie.calibration import calibrer_hors_banc, seuil_ajout
from hybride_unifie.cli import _cache_p1, _ecrire_json, _predire_p1
from hybride_unifie.diffusion import ConfigDiffusion, resoudre_diffusion_certifiee
from hybride_unifie.garde import GARDE_VERITE, verifier_scene_autorisee
from hybride_unifie.recoloration import MODES_P1, VERSION_P1
from hybride_unifie.vues import STRATEGIES, choisir_poses

N_VUES = 8


def _jeu_tier(objet: str) -> tuple[str, str]:
    if objet.startswith("sphere_"):
        return "martine", "d4"
    return ("synthetic-cluster" if objet[0] == "s" and objet[1:3].isdigit() else "martine"), "d8"


def _regions(cache: Path, objet: str, mode: str, poses, echelle, p1: str | None = None, pose: int = 0):
    from hybride_unifie.gnn.photometrie import extraire_regions_multi_vues_modes
    from hybride_unifie.gnn.types import ConfigPhotometrie

    jeu, tier = _jeu_tier(objet)
    if objet.startswith("sphere_"):
        jeu, objet = "spheres", objet.split("_", 1)[1]
    cfg = ConfigPhotometrie(
        taille_region_mm=1.4 if tier == "d8" else 2.0, mode_decoupage=mode, echelle_rvb=echelle,
        recoloration_mode=f"{VERSION_P1}_{p1}" if p1 else "defaut",
    )
    return extraire_regions_multi_vues_modes(
        jeu, objet, [N_VUES], {mode: cfg}, tier=tier, pose_cible=pose, cache_dir=cache / "gnn", poses=poses,
    )[N_VUES, mode]


def _surfels(cache: Path, objet: str, poses, strategie: str, pose: int = 0) -> dict:
    jeu, tier = _jeu_tier(objet)
    suffixe = f"_p{pose}" if pose else ""
    chemin = cache / "m1" / f"{objet}_{tier}_v{N_VUES}{suffixe}.npz"
    if not chemin.exists():
        extraire_cache_scene(jeu, objet, tier, n_vues=N_VUES, pose_cible=pose, sortie_npz=chemin,
                             poses=poses, strategie_vues="reflets" if strategie == "mixte" else strategie)
    c = charger_cache_npz(chemin)
    if c["meta"].get("strategie_vues", "reparties") != ("reflets" if strategie == "mixte" else strategie):
        raise ValueError(f"Cache {chemin} produit avec un autre choix de vues")
    return c


def _poses(objet: str, strategie: str, pose: int = 0, etage: str = "physique"):
    """`mixte` garde les vues réparties pour le réseau et choisit celles de la physique par reflets."""
    if strategie == "mixte":
        strategie = "reparties" if etage == "reseau" else "reflets"
    if strategie == "reparties":
        return None
    jeu, tier = _jeu_tier(objet)
    return choisir_poses(jeu, objet, tier, N_VUES, pose_cible=pose, strategie=strategie)[0]


def _modele(chemin: Path):
    import torch

    from hybride_unifie.gnn.modele import RegionPhysGNN

    modele = RegionPhysGNN()
    modele.load_state_dict(torch.load(chemin, map_location="cpu", weights_only=True)["model"])
    return modele.eval()


def calibrer(args) -> None:
    from hybride_unifie.gnn.solveur import calibrer_descente, calibrer_seuils_hors_banc
    from hybride_unifie.gnn.types import ConfigSolveur

    echelle = tuple(json.loads(args.echelle.read_text(encoding="utf-8"))["echelle_rvb"])
    refs = ("rock", "sphere_lambertian", "sphere_specular")
    poses = {o: _poses(o, args.strategie) for o in refs}
    poses_g = {o: _poses(o, args.strategie, etage="reseau") for o in refs}
    with GARDE_VERITE:
        r, sl, ss = (_regions(args.cache, o, args.mode, poses_g[o], echelle) for o in refs)
        modele, cfg0 = _modele(args.poids), ConfigSolveur(poids_varpro=0.0, raffiner_corridor_px=False)
        gnn = calibrer_seuils_hors_banc(modele, r, sl, ss, cfg_base=cfg0)
        gnn["descente"] = calibrer_descente(
            modele, [r, sl, ss], replace(cfg0, tau_loc=gnn["tau_loc"], tau_glob=gnn["tau_glob"]),
            gnn["sep_spheres_lamb_spec"],
        )
        m1 = calibrer_hors_banc(
            *(_surfels(args.cache, o, poses[o], args.strategie) for o in refs), cfg_base=ConfigDiffusion()
        )
    _ecrire_json(args.sortie / "calibration.json", {
        "strategie": args.strategie, "mode": args.mode, "echelle_rvb": echelle, "gnn": gnn, "m1": m1,
    })
    print("tau réseau", gnn["tau_loc"], gnn["k_nulls"], "descente", gnn["descente"], "tau physique", m1["tau_merge"], flush=True)


def predire(args) -> None:
    import torch

    from hybride_unifie.fusion import (
        absorber_groupes_inverifiables, fusionner_gnn_et_physique, raffiner_corridor_multivues_p1, segmenter_avec_temoins,
    )
    from hybride_unifie.gnn.types import ConfigSolveur

    torch.set_num_threads(args.fils)
    cal = json.loads((args.sortie / "calibration.json").read_text(encoding="utf-8"))
    if cal["strategie"] != args.strategie or cal["mode"] != args.mode:
        raise ValueError("Calibration faite pour un autre réglage")
    echelle = tuple(cal["echelle_rvb"])
    cfg_g = replace(ConfigSolveur(poids_varpro=0.0, raffiner_corridor_px=False),
                    tau_loc=cal["gnn"]["tau_loc"], tau_glob=cal["gnn"]["tau_glob"],
                    seuil_descente=cal["gnn"]["descente"]["seuil_descente"] if args.descente else 0.0)
    verifier = not args.sans_verification
    cfg_m = ConfigDiffusion(
        tau_merge=float(cal["m1"]["tau_merge"]), tau_ajout=seuil_ajout(cal["m1"]) if verifier else 0.0,
    )
    prior = np.asarray(cal["m1"]["c_illum_rig"], dtype=np.float32)
    modele = _modele(args.poids)
    for objet in args.scenes:
        verifier_scene_autorisee(objet)
        jeu, tier = _jeu_tier(objet)
        for pose in args.poses_cibles:
            t0 = time.perf_counter()
            poses = _poses(objet, args.strategie, pose)
            poses_g = poses if args.strategie != "mixte" else _poses(objet, args.strategie, pose, "reseau")
            with GARDE_VERITE:
                d = _regions(args.cache, objet, args.mode, poses_g, echelle, pose=pose)
                cm = _surfels(args.cache, objet, poses, args.strategie, pose)
                rm = resoudre_diffusion_certifiee(cm, cfg=cfg_m, c_illum_prior=prior)
                rg = segmenter_avec_temoins(modele, d, cfg_g, cm, cfg_m, prior)
                fusion, k, _ = fusionner_gnn_et_physique(rg.carte_pixels, rg.n_groupes, cm, rm, cfg_m, prior)
                if verifier:
                    fusion, n_petits = absorber_groupes_inverifiables(fusion, cm, cfg_m, prior)
                    k -= n_petits
                carte = raffiner_corridor_multivues_p1(
                    fusion, d.masque, jeu, objet, tier, n_vues=N_VUES, gains_led=cm["gains_led"],
                    c_illum=np.asarray(rm["diagnostics"]["c_illum"], dtype=np.float32), cfg=cfg_m,
                    pose_cible=pose, poses=cm["meta"]["poses"],
                )
                sorties = {"original": dict(carte=carte, gnn=rg.carte_pixels, fusion=fusion,
                                            physique=rm["carte_labels"], masque=d.masque)}
                for p1 in args.p1:
                    if pose:
                        raise ValueError("Contrôles P1 prévus sur la pose cible 0")
                    c1 = _cache_p1(cm, p1, "auto")
                    r1 = resoudre_diffusion_certifiee(c1, cfg=cfg_m, c_illum_prior=prior)
                    d1 = _regions(args.cache, objet, args.mode, poses_g, echelle, p1=p1)
                    etapes = {}
                    carte1, _ = _predire_p1(d1, c1, r1, mode=p1, modele=modele, cfg_g=cfg_g, device="cpu",
                                            cfg_m1=cfg_m, prior=prior, ray_backend="auto", intermediaires=etapes,
                                            verifier_petits=verifier)
                    sorties[p1] = dict(carte=carte1, physique=r1["carte_labels"], masque=d1.masque, **etapes)
                if GARDE_VERITE.verite_open_count:
                    raise RuntimeError("Lecture de vérité pendant la prédiction")
            for nom, z in sorties.items():
                np.savez_compressed(args.sortie / f"{objet}__p{pose}__{nom}.npz", **z)
            print(f"{objet} p{pose} K={k} coupes={rg.meta['coupes_descente']} poses={cm['meta']['poses']} {time.perf_counter() - t0:.0f}s", flush=True)


def noter(args) -> None:
    from donnees.evaluation import ari

    from hybride_unifie.evaluation import charger_gt_pose, evaluer_carte

    rapport = {}
    for f in sorted(args.sortie.glob("*__p*__*.npz")):
        objet, pose, nom = f.stem.split("__")
        with np.load(f) as z:
            z = {k: z[k] for k in z.files}
        masque = z["masque"].astype(bool)
        etages = [e for e in ("gnn", "fusion", "physique", "carte") if e in z]
        if objet.startswith("sphere_"):
            rapport[f.stem] = {e: {"k_pred_total": int(np.unique(z[e][masque]).size), "k_gt": 1} for e in etages}
            continue
        jeu, tier = _jeu_tier(objet)
        try:
            gt, _ = charger_gt_pose(jeu, objet, tier=tier, pose=int(pose[1:]))
        except FileNotFoundError:
            print(f"{f.stem:44s} non noté, vérité absente pour cette pose")
            continue
        rapport[f.stem] = {e: evaluer_carte(z[e], masque, gt, objet=objet) for e in etages}
        if nom != "original":
            with np.load(args.sortie / f"{objet}__{pose}__original.npz") as o:
                rapport[f.stem]["carte"]["ari_avec_original"] = float(ari(o["carte"][masque], z["carte"][masque]))
    _ecrire_json(args.sortie / "rapport.json", rapport)
    for cle, r in rapport.items():
        c = r["carte"]
        ligne = " ".join(f"{k}={c[k]:.4f}" for k in ("ari", "msym", "f1_b1", "ari_avec_original") if c.get(k) is not None)
        print(f"{cle:44s} K={c['k_pred_total']}/{c['k_gt']} {ligne}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("etape", choices=("calibrer", "predire", "noter"))
    p.add_argument("--strategie", choices=(*STRATEGIES, "mixte"), default="reflets")
    p.add_argument("--mode", choices=("geo_albedo", "geo"), default="geo_albedo")
    p.add_argument("--cache", type=Path, default=Path("runs/E010/cache"))
    p.add_argument("--sortie", type=Path, required=True)
    p.add_argument("--echelle", type=Path, default=Path("runs/E004/gnn/echelle_spheres.json"))
    p.add_argument("--poids", type=Path, default=Path("runs/gnn_v45/best.pt"))
    p.add_argument("--scenes", nargs="+", default=[])
    p.add_argument("--poses-cibles", type=int, nargs="+", default=[0])
    p.add_argument("--p1", nargs="*", choices=MODES_P1, default=[])
    p.add_argument("--descente", action="store_true", help="Essai E011, coupe vérifiée après RAG-1")
    p.add_argument("--sans-verification", action="store_true", help="Fusion d'E004, sans les contrôles d'E012")
    p.add_argument("--fils", type=int, default=4)
    args = p.parse_args()
    args.sortie.mkdir(parents=True, exist_ok=True)
    {"calibrer": calibrer, "predire": predire, "noter": noter}[args.etape](args)


if __name__ == "__main__":
    main()
