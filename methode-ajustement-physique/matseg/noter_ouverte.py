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


def reference_reservee(objet, points):
    """Ne pas confondre un brouillon ou une référence absente avec un objet uniforme."""
    from matseg.sources import labels_martine

    y, fiche = labels_martine(objet, "d8", points)
    if y is None or not fiche or fiche.get("version", 0) < 1:
        raise ValueError(f"{objet} : une annotation relue de version 1 au moins est requise")
    if y.shape != (len(points),) or not np.any(y >= 0):
        raise ValueError(f"{objet} : référence vide ou non alignée")
    if objet == "straw_hat" and np.unique(y[y >= 0]).size < 2:
        raise ValueError("straw_hat : vérifier le ruban et le tressage avant toute notation")
    return y, fiche


def noter(dossier, verite=None):
    from matseg import etape_c

    scores = {}
    for chemin in sorted(dossier.glob("*/partition.npz")):
        nom = chemin.parent.name
        objet = nom.rsplit("_d8_", 1)[0]
        if nom.startswith("sneakers_d4_"):
            objet = "sneakers"
        with np.load(chemin) as r:
            if objet == "moka_pot":
                y = etape_c.verite_moka(r["points"], verite)
            elif objet in ("plate", "straw_hat"):
                y, fiche = reference_reservee(objet, r["points"])
            elif objet == "sneakers":
                from matseg.sources import labels_martine
                y, fiche = labels_martine("sneakers", "d4", r["points"])
                if y is None:
                    raise ValueError("Labels relus de sneakers absents")
            elif objet == "rock":
                y = np.zeros(len(r["labels"]), int)
            elif objet == "lego":
                y = -np.load(racine()/"derived/mesures"/nom/"masque_transparent.npy")[r["ids"]].astype(int)
            else:
                y = reference_banc(nom, r["ids"], r["points"])
            scores[objet] = mesurer(y, r["labels"])
            if objet == "moka_pot":
                scores[objet]["verite_moka"] = verite or etape_c.VERITE_MOKA
            elif objet in ("sneakers", "plate", "straw_hat"):
                scores[objet]["version"] = fiche["version"]
                scores[objet]["indices_matieres"] = np.unique(y[y >= 0]).tolist()
            scores[objet]["exposes"] = int(r["expose"].sum())
            print(objet, scores[objet], flush=True)
    if not scores:
        raise ValueError("Aucune prédiction")
    return scores


def reference_banc(nom, ids, points):
    """Les faces ne sont valides que pour le maillage qui a servi à la prédiction."""
    table = racine()/"derived/mesures/synthetic-cluster"/nom
    verite = racine()/"synthetic-cluster"/nom.rsplit("_d8_", 1)[0]/"verite"
    if not np.array_equal(np.load(table/"points.npy", mmap_mode="r")[ids], points):
        raise ValueError(f"{nom} : prédiction et table non alignées")
    if (verite/"degradation.json").exists():
        from scipy.spatial import cKDTree
        indices = cKDTree(np.load(verite.parent/"gt/gt_pcd.npy")).query(points)[1]
        fichier = "materiau_pcd.npy"
    else:
        indices = np.load(table/"faces.npy")[ids]
        fichier = "materiau_faces.npy"
    return np.load(verite/fichier).ravel()[indices].astype(int) - 1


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
    from matseg.etape_c import option_verite
    ap = argparse.ArgumentParser(description=__doc__)
    option_verite(ap)
    ap.add_argument("--predictions", type=Path, default=Path("runs/E056/predictions"))
    ap.add_argument("--poids", type=Path, default=Path("runs/E055/local/meilleur.pt"))
    ap.add_argument("--partitions-seules", action="store_true", help="Sans réévaluation d'un réseau")
    args = ap.parse_args()
    torch.set_num_threads(2)
    resultats = dict(banc=noter(args.predictions, args.verite))
    if not args.partitions_seules:
        net = charger(args.poids)
        resultats.update(cylindres=inedits(net),
                         distances={f: valider(net, "cpu", 1024, f, 54123) for f in ("ggx", "beckmann")})
    (args.predictions/"scores.json").write_text(json.dumps(resultats, indent=2), encoding="utf-8")
