"""Comparaison appariée de la diffusion physique avec et sans corridor, sans GNN."""

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np

from hybride_unifie.cache import charger_cache_npz
from hybride_unifie.calibration import calibrer_hors_banc
from hybride_unifie.cli import SCENES_BASE, SCENES_HOMOGENES, SCENES_MULTI_D8, _cache_p1, _ecrire_json, _nom_cache
from hybride_unifie.diffusion import ConfigDiffusion, resoudre_diffusion_certifiee
from hybride_unifie.evaluation import charger_gt_pose, evaluer_carte
from hybride_unifie.fusion import raffiner_corridor_multivues_p1
from hybride_unifie.garde import GARDE_VERITE, verifier_scene_autorisee
from hybride_unifie.recoloration import MODES_P1, VERSION_P1, recolorer_exr


def predire(cache_dir: Path, sortie: Path, vues: int, energie_capteur: bool = False) -> dict:
    def charger(objet, tier):
        verifier_scene_autorisee(objet)
        return charger_cache_npz(cache_dir / _nom_cache(objet, tier, vues))

    base = ConfigDiffusion(energie_capteur=energie_capteur)
    calibration = calibrer_hors_banc(
        charger("rock", "d8"), cache_sphere_lamb=charger("sphere_lambertian", "d4"),
        cache_sphere_spec=charger("sphere_specular", "d4"), cfg_base=base,
    )
    cfg = replace(base, tau_merge=float(calibration["tau_merge"]))
    prior = np.asarray(calibration["c_illum_rig"], dtype=np.float32)
    _ecrire_json(sortie / "calibration.json", calibration)
    with GARDE_VERITE:
        for jeu, objet, tier in SCENES_BASE:
            original = charger(objet, tier)
            for mode in ([None, *MODES_P1] if objet == "s03_croisement" else [None]):
                nom = objet if mode is None else f"s03_recol_{mode}"
                print(f"[V={vues}] {nom}", flush=True)
                cache = original if mode is None else _cache_p1(original, mode, "auto")
                res = resoudre_diffusion_certifiee(cache, cfg=cfg, c_illum_prior=prior)
                carte = res["carte_labels"]
                apres = raffiner_corridor_multivues_p1(
                    carte, cache["masque"], jeu, objet, tier, n_vues=vues, gains_led=cache["gains_led"],
                    c_illum=np.asarray(res["diagnostics"]["c_illum"], dtype=np.float32), cfg=cfg,
                    recolor_fn=None if mode is None else (
                        lambda images, scene, pose, m=mode: recolorer_exr(images, scene.masque(pose), m)
                    ),
                )
                np.savez_compressed(sortie / f"{nom}.npz", masque=cache["masque"], m1=carte, corridor=apres)
        compte = GARDE_VERITE.verite_open_count + calibration["verite_open_count"]
    if compte:
        raise RuntimeError("Lecture de vérité pendant la prédiction")
    return {"calibration": calibration, "verite_open_count": compte, "protocole_p1": VERSION_P1,
            "energie_capteur": energie_capteur}


def noter(sortie: Path, variante: str) -> dict:
    from donnees.evaluation import ari

    scores = {}
    for jeu, objet, tier in SCENES_BASE:
        if objet.startswith("sphere_"):
            with np.load(sortie / f"{objet}.npz") as z:
                labels = z[variante][z["masque"].astype(bool)]
                scores[objet] = {"k_pred_total": int(np.unique(labels[labels >= 0]).size)}
            continue
        gt, _ = charger_gt_pose(jeu, objet, tier=tier, pose=0)
        with np.load(sortie / f"{objet}.npz") as z:
            masque = z["masque"].astype(bool)
            original = z[variante]
        scores[objet] = evaluer_carte(original, masque, gt, objet=objet)
        if objet == "s03_croisement":
            for mode in MODES_P1:
                nom = f"s03_recol_{mode}"
                with np.load(sortie / f"{nom}.npz") as z:
                    if not np.array_equal(masque, z["masque"]):
                        raise ValueError(f"Masque modifié pour {nom}")
                    carte = z[variante]
                ev = evaluer_carte(carte, masque, gt, objet=objet)
                ev["ari_avec_original"] = float(ari(original[masque], carte[masque]))
                ev["abs_delta_ari"] = abs(ev["ari"] - scores[objet]["ari"])
                scores[nom] = ev
    multi = [scores[s] for s in sorted(SCENES_MULTI_D8)]
    bilan = {k: float(np.mean([s[k] for s in multi])) for k in ("ari", "msym", "miou", "f1_b1")}
    bilan["exact_k"] = sum(s["k_pred_total"] == s["k_gt"] for s in multi)
    bilan["homogenes_k1"] = sum(scores[s]["k_pred_total"] == 1 for s in SCENES_HOMOGENES)
    return {"synthese": bilan, "scenes": scores}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--sortie", type=Path, required=True)
    parser.add_argument("--energie-capteur", action="store_true")
    parser.add_argument("--vues", type=int, nargs="+", choices=(1, 8), default=[1, 8])
    args = parser.parse_args()
    for vues in args.vues:
        sortie = args.sortie / f"v{vues}"
        rapport = predire(args.cache_dir, sortie, vues, args.energie_capteur)
        for variante in ("m1", "corridor"):
            rapport[variante] = noter(sortie, variante)
            print(variante, rapport[variante]["synthese"], flush=True)
        _ecrire_json(sortie / "rapport.json", rapport)


if __name__ == "__main__":
    main()
