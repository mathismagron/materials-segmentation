"""E065. Appliquer la règle figée à une table de mesures. Aucun accès aux annotations."""
import argparse
import colorsys
import json
from pathlib import Path

import numpy as np
import torch

from matseg.acquisitions_s27 import POIDS
from matseg.apprendre import charger
from matseg.partition_ouverte import appuis, ouvrir
from matseg.selection_s28 import segmenter
from matseg.vues_s28 import extraire


def exporter(t, ids, net, dossier, graine=63, *, confirmation=False):
    import trimesh

    if dossier.exists():
        raise FileExistsError(dossier)
    r = extraire(t, ids, net, graine)
    p, n = r["points"], r["normales"]
    z, info = segmenter(p, n, r["signatures"], r["comptes"])
    if confirmation:
        from matseg.confirmation import confirmer, demander_pics
        from matseg.vues_s28 import pics
        info["pics_calcules"] = demander_pics(z, info["choix"])
        if info["pics_calcules"]:
            avant = z
            z = confirmer(z, info["choix"], pics(t, ids))
            info["fusion"] = not np.array_equal(avant, z)
    couleurs = np.array([colorsys.hsv_to_rgb((.54+.618*i) % 1, .77, .92) for i in range(z.max()+1)])
    dossier.mkdir(parents=True, exist_ok=False)
    trimesh.PointCloud(p, colors=np.round(couleurs[z]*255).astype(np.uint8)).export(str(dossier/"materiaux.ply"))
    np.savez_compressed(dossier/"partition.npz", ids=ids, points=p, normales=n, labels=z,
                        expose=appuis(r["comptes"][0])[1], origine="e066" if confirmation else "e065",
                        poses_a=r["poses_a"], poses_b=r["poses_b"])
    (dossier/"decision.json").write_text(json.dumps(info, indent=2, allow_nan=False), encoding="utf-8")
    print(dossier, info["choix"], np.bincount(z).tolist(), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tables", type=Path, nargs="+")
    ap.add_argument("--points", type=int, default=6000)
    ap.add_argument("--sortie", type=Path, required=True)
    ap.add_argument("--confirmation", action="store_true", help="Fusion par les pics d'E037 si nécessaire (E066)")
    args = ap.parse_args()
    if args.points < 1:
        ap.error("Nombre de points positif attendu")
    if len(set(p.name for p in args.tables)) != len(args.tables) or args.sortie.exists():
        ap.error("Utiliser des noms de tables distincts et une sortie neuve")
    torch.set_num_threads(4)
    net = charger(POIDS)
    for dossier in args.tables:
        t = ouvrir(dossier)
        taille = len(t["points"])
        ids = np.sort(np.random.default_rng(0).choice(taille, min(args.points, taille), replace=False))
        exporter(t, ids, net, args.sortie/dossier.name, confirmation=args.confirmation)


if __name__ == "__main__":
    main()
