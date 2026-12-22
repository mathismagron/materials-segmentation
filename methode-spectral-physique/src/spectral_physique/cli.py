"""Interface en ligne de commande (`calibrer`, `segmenter`) sous GARDE_VERITE stricte."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

import numpy as np

from spectral_physique.calibration import sauvegarder_calibration
from spectral_physique.garde import GARDE_VERITE, verifier_scene_autorisee
from spectral_physique.pipeline import calibrer_depuis_dossiers, segmenter_scene


def _parser_poses(valeur: str | None) -> list[int] | None:
    if not valeur:
        return None
    return [int(x.strip()) for x in valeur.split(",") if x.strip()]


def _construire_parseur() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="spectral-physique",
        description="Segmentation de materiaux 100 % CPU, sans NN ni VFM, sous GARDE_VERITE.",
    )
    sub = p.add_subparsers(dest="commande", required=True)

    p_cal = sub.add_parser("calibrer", help="Calibre les planchers de bruit et seuils sur rock + 2 spheres.")
    p_cal.add_argument("--rock", required=True, help="Dossier de la scene rock (d8).")
    p_cal.add_argument("--lambertian", required=True, help="Dossier de la sphere lambertienne.")
    p_cal.add_argument("--specular", required=True, help="Dossier de la sphere speculaire.")
    p_cal.add_argument("--poses", default=None, help="Liste de poses separees par des virgules.")
    p_cal.add_argument("--sortie", required=True, help="Fichier JSON de sortie des parametres calibres.")

    p_seg = sub.add_parser("segmenter", help="Segmente une scene sous GARDE_VERITE (verite_open_count == 0).")
    p_seg.add_argument("--scene", required=True, help="Dossier de la scene autorisee.")
    p_seg.add_argument("--sortie", required=True, help="Dossier ou fichier .npy de sortie.")
    p_seg.add_argument("--poses", default=None, help="Liste de poses separees par des virgules.")
    p_seg.add_argument("--v1", action="store_true", help="Active le regime vue unique V=1 (diffusion harmonique).")
    p_seg.add_argument("--exr-v1", default=None, choices=("iso", "gains", "noniso3x"), help="Controle exr_v1 sur EXR bruts.")
    p_seg.add_argument("--calibration", default=None, help="JSON issu de la commande `calibrer`.")
    p_seg.add_argument("--cache-dir", default=None, help="Dossier de cache compact .npz des descripteurs.")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = _construire_parseur()
    args = parser.parse_args(argv)

    if args.commande == "calibrer":
        dossiers = {
            "rock": Path(args.rock),
            "lambertian": Path(args.lambertian),
            "specular": Path(args.specular),
        }
        cal = calibrer_depuis_dossiers(dossiers, poses=_parser_poses(args.poses))
        assert GARDE_VERITE.verite_open_count == 0
        cible = sauvegarder_calibration(args.sortie, cal)
        print(json.dumps({"statut": "ok", "calibration": str(cible), "verite_open_count": 0}))
        return 0

    if args.commande == "segmenter":
        scene = Path(args.scene)
        verifier_scene_autorisee(scene)
        res = segmenter_scene(
            chemin_scene=scene,
            poses=_parser_poses(args.poses),
            regime_v1=bool(args.v1),
            mode_exr_v1=args.exr_v1,
            calibration=args.calibration,
            cache_dir=args.cache_dir,
        )
        assert GARDE_VERITE.verite_open_count == 0
        assert res.couverture_masque == 1.0 or not res.masque.any()

        sortie = Path(args.sortie)
        if sortie.suffix == ".npy":
            sortie.parent.mkdir(parents=True, exist_ok=True)
            np.save(sortie, res.carte_labels.astype(np.int32))
            meta_path = sortie.with_suffix(".json")
        else:
            sortie.mkdir(parents=True, exist_ok=True)
            np.save(sortie / "carte_labels.npy", res.carte_labels.astype(np.int32))
            if res.confiance is not None:
                np.save(sortie / "confiance.npy", res.confiance.astype(np.float32))
            meta_path = sortie / "resume.json"

        resume = {
            "scene": str(scene),
            "k_pred": int(res.k_pred),
            "couverture_masque": float(res.couverture_masque),
            "verite_open_count": 0,
            "regime_v1": bool(args.v1),
            "mode_exr_v1": args.exr_v1,
        }
        meta_path.write_text(json.dumps(resume, indent=2, sort_keys=True), encoding="utf-8")
        print(json.dumps(resume))
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
