"""Note la carte du réseau seul à partir des régions déjà en cache, sans relire les images (E018 à E020).

Une ligne JSON par cas : scène, pose, ARI, mSym, F1 à 1 px, K trouvé, K vrai. Avec `--comparer`, compare deux de ces fichiers.

`python outils/diagnostics/reseau_seul.py --cache runs/E017/cache_A --calibration runs/E017/A/pose/calibration.json --sortie a.jsonl s11_camera_cinema:0`
`python outils/diagnostics/reseau_seul.py --comparer depart.jsonl essai.jsonl`
"""

import argparse
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import torch

MESURES = ("ari", "msym", "f1_b1", "k_pred_total", "k_gt")


def charger_regions(cache: Path, scene: str, pose: int, mode: str):
    from hybride_unifie.gnn.photometrie import charger_regions_npz

    for f in sorted((cache / "gnn").glob(f"*_{scene}_*.json")):
        meta = json.loads(f.read_text(encoding="utf-8")).get("meta", {})
        if meta["poses"][0] == pose and len(meta["poses"]) == 8 and meta["mode_cle"] == mode:
            return charger_regions_npz(f.with_suffix(""), hash_attendu=f.stem.split("_")[-1])
    raise FileNotFoundError(f"Pas de régions à huit vues pour {scene} pose {pose} ({mode}) dans {cache}")


def noter(a) -> None:
    from hybride_unifie.banc_poses import _modele
    from hybride_unifie.evaluation import charger_gt_pose, evaluer_carte
    from hybride_unifie.gnn.solveur import segmenter_regions
    from hybride_unifie.gnn.types import ConfigSolveur

    torch.set_num_threads(a.fils)
    seuils = json.loads(a.calibration.read_text(encoding="utf-8"))["gnn"]
    cfg = replace(ConfigSolveur(poids_varpro=0.0, raffiner_corridor_px=False), tau_loc=seuils["tau_loc"], tau_glob=seuils["tau_glob"])
    modele = _modele(a.poids)
    with a.sortie.open("a", encoding="utf-8") as sortie:
        for cas in a.cas:
            scene, pose = cas.split(":")
            d = charger_regions(a.cache, scene, int(pose), "geo_albedo_mr" if a.micro_pentes else "geo_albedo")
            carte = segmenter_regions(modele, d, cfg).carte_pixels
            gt, _ = charger_gt_pose(d.meta["jeu"], scene, tier=d.meta["tier"], pose=int(pose))
            e = evaluer_carte(carte, d.masque, gt, objet=scene)
            ligne = [scene, int(pose), *(None if e.get(m) is None else float(e[m]) for m in MESURES)]
            sortie.write(json.dumps(ligne) + "\n")
            print(ligne, flush=True)


def comparer(depart: Path, essai: Path) -> None:
    def lire(f: Path) -> dict:
        lignes = map(json.loads, f.read_text(encoding="utf-8").splitlines())
        return {(s, p): [0.0 if v is None or v != v else v for v in r] for s, p, *r in lignes}

    A, B = lire(depart), lire(essai)
    communs = sorted(set(A) & set(B))
    multi, temoins = [c for c in communs if A[c][4] > 1], [c for c in communs if A[c][4] == 1]
    for nom in sorted({c[0] for c in multi}) + ["ensemble"]:
        q = [c for c in multi if nom in ("ensemble", c[0])]
        if q:
            print(f"{nom:24s} n={len(q):3d} " + "  ".join(
                f"{m} {np.mean([A[c][i] for c in q]):.3f} -> {np.mean([B[c][i] for c in q]):.3f}" for i, m in enumerate(MESURES[:3])))
    print(f"témoins entiers {sum(A[c][3] == 1 for c in temoins)} -> {sum(B[c][3] == 1 for c in temoins)} sur {len(temoins)}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cas", nargs="*", help="scène:pose")
    p.add_argument("--comparer", type=Path, nargs=2, metavar=("DEPART", "ESSAI"))
    p.add_argument("--cache", type=Path)
    p.add_argument("--calibration", type=Path)
    p.add_argument("--poids", type=Path, default=Path("runs/gnn_v45/best.pt"))
    p.add_argument("--micro-pentes", action="store_true")
    p.add_argument("--sortie", type=Path)
    p.add_argument("--fils", type=int, default=4)
    a = p.parse_args()
    if a.comparer:
        comparer(*a.comparer)
    elif a.cas and a.cache and a.calibration and a.sortie:
        noter(a)
    else:
        p.error("Donner --comparer, ou bien --cache, --calibration, --sortie et au moins un cas")


if __name__ == "__main__":
    main()
