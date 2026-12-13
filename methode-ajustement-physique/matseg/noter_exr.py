"""Évaluation après les prédictions. Seul module E019 qui consulte les étiquettes."""
import argparse
import io
import json
import tarfile

import numpy as np
from scipy.optimize import linear_sum_assignment

from matseg.ajustement import ari
from matseg.banc_exr import DOSSIER, CORRIGE, PERTURBE, NOMS, racine


def verite(nom):
    with tarfile.open(racine() / "cluster/banc.tar") as archive:
        buf = archive.extractfile(f"banc/{nom}/verite/geometrie.npz").read()
    with np.load(io.BytesIO(buf)) as g:
        return g["materiau_face"].ravel()[np.load(DOSSIER / nom / "faces_evaluation.npy")].astype(int)


def scores(y, z, vus):
    n = max(int(z.max()), int(y.max())) + 1
    t = np.zeros((n, n), int)
    np.add.at(t, (y, z), 1)
    unions = t.sum(1)[:, None] + t.sum(0)[None, :] - t
    iou = t / np.maximum(unions, 1)
    _, j = linear_sum_assignment(-iou)
    aligned = np.argsort(j)[z]
    stats = {"k": len(np.unique(z)), "ari": ari(y, z), "miou": float(iou[np.arange(n), j].mean()),
             "ari_vus": ari(y[vus], z[vus]), "erreurs_vus": int((y[vus] != aligned[vus]).sum()),
             "erreurs_non_vus": int((y[~vus] != aligned[~vus]).sum()), "confusion": t[:, j].tolist(),
             "par_matiere": []}
    for a in range(y.max()+1):
        inter = t[a, j[a]]
        stats["par_matiere"].append(dict(iou=float(iou[a, j[a]]), precision=float(inter/max(1,t[:, j[a]].sum())),
                                         rappel=float(inter/t[a].sum())))
    return stats, aligned


def noter(nom, methodes, plateau=True, bruit=False):
    dossier = (PERTURBE if bruit else CORRIGE if plateau else DOSSIER) / nom
    labels = {m: np.load(dossier / (m + ".npy")) for m in methodes}
    y = verite(nom)
    with np.load(DOSSIER / nom / "mesures.npz") as f:
        vus = f["vus"]
    for m, z in labels.items():
        stats, _ = scores(y, z, vus)
        (dossier / (m + "_scores.json")).write_text(json.dumps(stats, indent=2), encoding="utf-8")
        print(nom, m, stats)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scenes", choices=NOMS, nargs="+")
    ap.add_argument("--methodes", nargs="+", choices=["e016", "pics", "verifies"], default=["e016", "pics", "verifies"])
    options = ap.add_mutually_exclusive_group()
    options.add_argument("--sans-plateau", action="store_true")
    options.add_argument("--bruit", action="store_true")
    args = ap.parse_args()
    for nom in args.scenes:
        noter(nom, args.methodes, not args.sans_plateau, args.bruit)
