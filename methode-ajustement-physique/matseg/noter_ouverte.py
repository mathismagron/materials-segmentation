"""E056. Notation après écriture des partitions et contrôles procéduraux."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
import torch

from matseg.ajustement import ari
from matseg.apprendre import charger, valider
from matseg.materiaux_continus import profil, simuler
from matseg.mesures import racine
from matseg.partition_ouverte import partition


def mesurer(y, labels):
    avis = y >= 0
    _, vrai = np.unique(y[avis], return_inverse=True)
    _, pred = np.unique(labels[avis], return_inverse=True)
    t = np.zeros((int(vrai.max()+1), int(pred.max()+1)), int)
    np.add.at(t, (vrai, pred), 1)
    iou = t/(t.sum(1, keepdims=True)+t.sum(0)-t)
    a, b = linear_sum_assignment(-iou)
    scores = np.zeros(len(t))
    scores[a] = iou[a, b]
    return dict(k=len(np.unique(labels)), cible=len(t), notes=int(avis.sum()),
                miou=float(scores.mean()), ari=ari(vrai, pred),
                unique=float(t.sum(1).max()/t.sum()/len(t)), iou=scores.tolist())


def noter(dossier):
    from matseg.etape_c import annoter_moka

    scores = {}
    for chemin in sorted(dossier.glob("*/partition.npz")):
        nom = chemin.parent.name
        objet = nom.rsplit("_d8_", 1)[0]
        with np.load(chemin) as r:
            if objet == "moka_pot":
                y = annoter_moka(r["points"])
            elif objet == "rock":
                y = np.zeros(len(r["labels"]), int)
            elif objet == "lego":
                y = -np.load(racine()/"derived/mesures"/nom/"masque_transparent.npy")[r["ids"]].astype(int)
            else:
                faces = np.load(racine()/"derived/mesures/synthetic-cluster"/nom/"faces.npy")
                y = np.load(racine()/"synthetic-cluster"/objet/"verite/materiau_faces.npy")[faces[r["ids"]]]
            scores[objet] = mesurer(y, r["labels"])
            scores[objet]["exposes"] = int(r["expose"].sum())
            print(objet, scores[objet], flush=True)
    if not scores:
        raise ValueError("Aucune prédiction")
    return scores


@torch.no_grad()
def inedits(net):
    # Couverture dense. Les régions extrêmes du cylindre ont la même matière.
    t, h = np.meshgrid(np.linspace(0, 2*np.pi, 48, endpoint=False), np.linspace(-1, 1, 40))
    n = np.stack([np.cos(t), np.sin(t), np.zeros_like(h)], -1).reshape(-1, 3)
    xyz = 40*n.copy()
    xyz[:, 2] = h.ravel()*60
    mats = torch.tensor([[.025, .04, .04, .04, 0.], [.46, .04, .04, .04, 0.],
                         [.115, .04, .04, .04, 0.], [.18, .94, .64, .25, 1.],
                         [.18, .57, .58, .60, 1.]])
    bilan = {}
    for k in range(1, 6):
        y = (np.arange(40)[:, None]*(k+1)//40 % k).repeat(48, 1).ravel()
        sorties = []
        for couleur in (.08, .82):
            torch.manual_seed(5600+k)
            x, nb = profil(*simuler(mats[y], vues=16, leds=26, albedo=torch.full((len(y), 3), couleur)))
            sorties.append(partition(xyz, n, net(x).numpy(), nb.numpy())[0])
        a, b = sorties
        bilan[k] = dict(sombre=mesurer(y, a), clair=mesurer(y, b), accord=ari(a, b))
        print(k, bilan[k], flush=True)
    return bilan


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--predictions", type=Path, default=Path("runs/E056/predictions"))
    ap.add_argument("--poids", type=Path, default=Path("runs/E055/local/meilleur.pt"))
    args = ap.parse_args()
    torch.set_num_threads(2)
    net = charger(args.poids)
    resultats = dict(banc=noter(args.predictions), cylindres=inedits(net),
                     distances={f: valider(net, "cpu", 1024, f, 54123) for f in ("ggx", "beckmann")})
    (args.predictions/"scores.json").write_text(json.dumps(resultats, indent=2), encoding="utf-8")
