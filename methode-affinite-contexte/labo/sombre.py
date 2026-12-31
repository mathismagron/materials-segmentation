"""E200 : la même matière teinte autrement, lue dans le canal le plus sombre.

    python -m labo.sombre photos <photos de labo.lampes> <sortie>
        Les mêmes photos, réduites à leur canal le plus sombre, répété trois fois. Rien n'est inventé : un cuir rouge n'est rouge que dans le rouge. Dans le vert, son albédo est celui du cuir noir.
    python -m labo.sombre substituer <mesures de labo.reunir, photos ordinaires> <les mêmes, photos sombres> <sortie> --objets a,b --vives <photos de labo.lampes --vive>
        La correction à ajouter entre deux pièces (`labo.reunir faire --plus <sortie>:1`) : la cote lue au canal sombre prend la place de l'ordinaire, seulement quand la teinture peut tout expliquer.

Une teinture change l'albédo, ni le reflet blanc ni le relief. Nos avis font pourtant baisser leur cote quand la clarté change (E193). Le canal le plus sombre met les deux coloris à la même clarté.
Quatre conditions, fixées avant toute lecture : clartés moyennes à plus de 1,8 fois l'une de l'autre, canaux sombres à moins de 2 fois, écart sombre sous la moitié de l'écart ordinaire, et aucune pièce métallique (la couleur du reflet d'un métal fait partie de sa matière).
Un blanc et un noir n'ont pas de canal commun : cette mesure n'en dit rien.
"""

import argparse
import shutil
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from labo.pic import METAL

CLAIR, PROCHE, MOITIE = np.log(1.8), np.log(2.0), 0.5


def assombrir(image, masque):
    """`image` [h, w, 3] uint8 : le plus petit des trois canaux, répété, dans l'objet. Le fond ne change pas."""
    return np.where(masque[..., None], image.min(2, keepdims=True).repeat(3, 2), image)


def une_vue(f, sortie):
    from PIL import Image

    with np.load(f) as z:
        masque = z["masque"]
    for im in sorted(f.parent.glob(f"{f.stem}_*.png")):
        Image.fromarray(assombrir(np.asarray(Image.open(im).convert("RGB")), masque)).save(sortie / im.name)
    shutil.copyfile(f, sortie / f.name)


def permises(L, force):
    """Couples de pièces que la teinture peut expliquer. `L` [pièces, 3] : logarithme de l'albédo par canal. `force` : celle de leur reflet."""
    clair, sombre = np.log(np.exp(L).mean(1)), L.min(1)
    ecart = lambda x: np.abs(x[:, None] - x[None])
    return (ecart(clair) > CLAIR) & (ecart(sombre) < PROCHE) & (ecart(sombre) < MOITIE * ecart(clair)) & (np.maximum(force[:, None], force) < METAL)


def sans_les_vues(X, tours=20):
    """`X` [vues, pièces] : logarithme d'une clarté, à un gain près par vue, NaN si la pièce n'y est pas. Rend celui de chaque pièce, gains retirés."""
    v = np.zeros(len(X))
    with np.errstate(all="ignore"):
        for _ in range(tours):
            k = np.nanmedian(X - v[:, None], 0)
            v = np.nan_to_num(np.nanmedian(X - k, 1))
    return k


def albedo_des_pieces(M, photos):
    """[pièces, 3] : logarithme de l'albédo par canal, à une constante près, lu dans l'image de base. `photos` : exposées sur leur plus forte couleur (`labo.lampes --vive`), sinon un rouge vif est coupé à 1. NaN pour une pièce jamais vue."""
    import warnings

    from PIL import Image

    from labo.pieces3d import lineaire

    K, X = len(M["n"]), []
    for cas, (piece, place) in M["vues"].items():
        h, w, q = (int(x) for x in place["forme"])
        im = lineaire(np.asarray(Image.open(photos / f"{cas}__0_base.png").convert("RGB")) / 255.0)
        c = np.log(im.reshape(h, q, w, q, 3).mean((1, 3)).reshape(-1, 3)[place["cellules"]] + 1e-3)
        X.append([np.median(c[piece == k], 0) if (piece == k).sum() >= 5 else np.full(3, np.nan) for k in range(K)])
    X = np.array(X)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        g = sans_les_vues(X.reshape(len(X), -1))  # un seul gain par vue, le même pour les trois canaux
    return g.reshape(K, 3)


def correction(M, D, photos):
    """(cote à ajouter [K, K], 1 où elle parle, couples permis)."""
    from labo.reunir import FORCE, PIC, SUR

    n = np.asarray(M["n"], float)
    assert np.array_equal(M["l"], D["l"]) and np.array_equal(n, D["n"]), f"{M['objet']} : les deux lectures n'ont pas les mêmes pièces"
    force = (M["sommes"][:, FORCE] / np.maximum(M["sommes"][:, SUR], 1e-9))[:, PIC].max(1)
    with np.errstate(invalid="ignore"):
        ok = permises(albedo_des_pieces(M, photos), force) & (n[:, None] * n > 0)
    return np.where(ok, (np.asarray(D["T"]) - np.asarray(M["T"])) / np.maximum(n[:, None] * n, 1e-9), 0), ok.astype(float)


def un_objet(objet, a):
    import torch

    from labo.trame import empreinte

    M, D = (torch.load(d / f"{objet}.pt", weights_only=False) for d in (a.ordinaires, a.sombres))
    c, ok = correction(M, D, a.vives)
    np.savez(a.sortie / f"{objet}.npz", cote=c, sure=ok, pieces=empreinte(np.asarray(M["l"])), bornes=np.array([-20.0, 20.0]))
    i = np.triu(ok, 1) > 0
    return objet, int(i.sum()), float(np.median(c[i])) if i.any() else 0.0


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    q = s.add_parser("photos")
    q.add_argument("photos", type=Path)
    r = s.add_parser("substituer")
    r.add_argument("ordinaires", type=Path)
    r.add_argument("sombres", type=Path)
    r.add_argument("--objets", type=lambda x: x.split(","), required=True)
    r.add_argument("--vives", type=Path, required=True, help="photos de `labo.lampes reel --vive`, où lire l'albédo")
    for x in (q, r):
        x.add_argument("sortie", type=Path)
        x.add_argument("--fils", type=int, default=4)
    q.add_argument("--objets", type=lambda x: x.split(","))
    a = p.parse_args(argv)
    a.sortie.mkdir(parents=True, exist_ok=True)
    assert "straw_hat" not in (a.objets or []), "straw_hat ne se lit pas ici"
    with ProcessPoolExecutor(a.fils) as ex:
        if a.commande == "photos":
            F = [f for f in sorted(a.photos.glob("*.npz")) if a.objets is None or any(f.name.startswith(f"{o}_") for o in a.objets)]
            F = [f for f in F if not f.name.startswith("straw_hat") and not (a.sortie / f.name).exists()]
            list(ex.map(partial(une_vue, sortie=a.sortie), F))
            print(len(F), "vues assombries")
            return
        for o, combien, c in ex.map(partial(un_objet, a=a), a.objets):
            print(f"{o:16s} {combien:5d} couples de pièces que la teinture peut expliquer, correction médiane {c:+.2f}", flush=True)


if __name__ == "__main__":
    principal()
