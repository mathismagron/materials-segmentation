"""E252 : quels vrais tissus une tête confond-elle ?

    python -m labo.voisins <montages de labo.robocloth monter> <table.npz> --tete <tete.pt> [--n 800]

Chaque montage dit de quels tissus il est fait. La tête le lit comme à l'apprentissage, sa description se moyenne par tissu, et `cotes` dit ce qu'elle pense de chaque couple, sur tous les montages à la fois.
`labo.robocloth monter --voisins <table.npz>` fabrique ensuite des montages de tissus qu'elle confond. Pourquoi : sur de vraies matières franches P9 fait déjà 0,98 (E240), et un lot qu'une tête résout ne lui apprend rien.
Ses fautes sur de vrais objets sont entre matières voisines : quatre tissus blancs de `sneakers`, trois peluches d'une baleine.
"""

import argparse
from pathlib import Path

import numpy as np
import torch


@torch.no_grad()
def table(a):
    from labo.tete_fine import Octets, charger_etat, transformer
    from labo.tete_lampes import descripteurs

    tete, modele = charger_etat(a.tete, a.dev)
    somme, compte = {}, {}
    fichiers = sorted((a.montages / "lampes").glob("*_0.npz"))[: a.n]
    for i, f in enumerate(fichiers):
        with np.load(f) as z:
            tissus, coloris = z["tissus"], z["coloris"]
        v = Octets([("simulee", {"fichier": str(f)}, (11, i))], 5)[0][0]
        v = (*v[:3], torch.from_numpy(coloris.astype(np.int32)), *v[4:])  # une étiquette par tissu, même deux coloris d'une étoffe
        toiles, base, e, _, _, relief = transformer(v, a.cote, a.dev, 0.0)
        with torch.autocast("cuda", torch.bfloat16, enabled=a.dev.startswith("cuda")):
            z_ = tete(descripteurs(modele, toiles, a.dev), toiles, base, *relief).float()
        for t in torch.unique(e[e > 0]).tolist():
            ici = e == t
            if int(ici.sum()) >= 200:
                k = int(tissus[t - 1])
                somme[k] = somme.get(k, 0) + z_[:, ici].mean(1).double().cpu().numpy()
                compte[k] = compte.get(k, 0) + 1
    ids = sorted(somme)
    Z = np.stack([somme[k] / compte[k] for k in ids])
    cotes = tete.biais.item() - ((Z[:, None] - Z[None]) ** 2).sum(-1)
    np.savez(a.sortie, tissus=np.array(ids), cotes=cotes.astype(np.float32), vus=np.array([compte[k] for k in ids]))
    haut = cotes[np.triu_indices(len(ids), 1)]
    print(len(ids), "tissus,", len(fichiers), "montages. Couples différents dits « même » :", round(100 * float((haut > 0).mean()), 1), "%", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("montages", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--tete", type=Path, required=True)
    p.add_argument("--n", type=int, default=800)
    p.add_argument("--cote", type=int, default=768)
    p.add_argument("--dev", default="cuda")
    table(p.parse_args())
