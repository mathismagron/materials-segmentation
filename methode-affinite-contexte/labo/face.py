"""Relief fin lu dans la photo qui voit chaque point le plus de face, en bandes de fréquence mesurées en millimètres (E101).

python -m labo.face <rasters> <faces> [--photos] [--fils 12]
`rasters` : dossier de `labo.sim2.produire` ou de `labo.trace.extraire` (`<n>_<vue>.pt`), ou avec `--photos` celui de `labo.refs` (`<cas>__<rang>.pt`).
Écrit `<faces>/<scène ou cas>.npz`. Rien n'est tracé ni extrait à nouveau : ces fichiers gardent déjà les pentes de chaque vue lue, au pixel.

`texture()` (`descripteurs.py`) lit les pentes de la seule vue de référence, en pixels. Pencher un tissu y change autant les canaux que changer de tissu. Ici,
chaque cellule cherche le même point de la surface dans les autres vues lues de la scène, et prend le relief de celle qui le voit le plus de face.
Aucune étiquette n'est lue.
"""

import argparse
import math
import random
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from scipy.spatial import cKDTree

from affinite_contexte.descripteurs import N_CANAUX, _flou
from labo.sim2.stockage import lire_lecture

NIVEAUX = np.geomspace(0.08, 2.5, 9)  # flous successifs, en mm. Deux niveaux qui se suivent isolent des périodes d'environ 0,45, 0,7, 1,1, 1,6, 2,5, 3,8, 5,9 et 9 mm
N_BANDES = len(NIVEAUX) - 1
N_FACE = N_BANDES + 4  # puis : confiance de la normale, inclinaison dans la vue choisie, ce qu'on y gagne, taille du pixel
PLANCHER = 3e-5        # énergie sous laquelle deux pentes ne se distinguent plus, comme dans `texture`
FENETRE_MM = 1.0       # plus petite fenêtre où l'on moyenne une énergie
I_COS, I_TAILLE = N_CANAUX - 9, N_CANAUX - 1  # inclinaison de la surface face à la caméra, logarithme de la taille d'une cellule


def taille_pixel(d):
    """Millimètres par pixel d'une vue. Le canal de taille est borné : au-delà, on relit l'écart entre cellules voisines d'une même ligne."""
    v = float(d["x"][I_TAILLE].float().median())
    if abs(v) < 0.99:
        return 0.5 * math.exp(v) / d["q"]
    y, x = torch.nonzero(d["masque"], as_tuple=True)
    P = d["P"].float()
    suit = (y[1:] == y[:-1]) & (x[1:] == x[:-1] + 1)
    return float((P[1:] - P[:-1])[suit].norm(dim=1).quantile(0.1)) / d["q"]


def _lisser(x, m, sigma):
    """Moyenne gaussienne de `x` [C, H, W] sur les seuls pixels de l'objet `m` [1, H, W]. Les grands flous se calculent sur une image réduite."""
    if sigma < 0.4:
        return x
    f = 2 ** max(0, int(math.log2(sigma / 3))) if sigma > 6 else 1
    y = torch.cat([x * m, m])
    H, W = m.shape[1:]
    if f > 1:
        y = F.avg_pool2d(F.pad(y, (0, -W % f, 0, -H % f)), f)
        sigma = math.sqrt(sigma**2 - (f**2 - 1) / 12) / f
    y = _flou(y, sigma)
    if f > 1:
        y = F.interpolate(y[None], scale_factor=f, mode="bilinear", align_corners=False)[0, :, :H, :W]
    return y[:-1] / y[-1:].clamp_min(0.05)


@torch.no_grad()
def bandes(d, dev="cpu"):
    """Relief d'une vue, par cellule : [Nc, N_BANDES + 2], puis la taille du pixel. Une bande trop fine pour le pixel vaut 0."""
    mp, q, pas = d["masque_px"].to(dev), d["q"], taille_pixel(d)
    rel = torch.zeros(3, *mp.shape, device=dev)
    rel[:, mp] = d["relief"][[0, 1, 5]].to(dev).float()  # deux pentes photométriques et leur confiance
    m = mp.float()[None]
    par_cellule = lambda x: (F.avg_pool2d((x * m)[None], q)[0] / F.avg_pool2d(m[None], q)[0].clamp_min(1e-6))[:, d["masque"].to(dev)]
    avant, s = _lisser(rel[:2], m, NIVEAUX[0] / pas), []
    for haut in NIVEAUX[1:]:
        apres = _lisser(rel[:2], m, haut / pas)
        if haut / pas < 0.7:
            s.append(torch.zeros(1, int(d["masque"].sum()), device=dev))
        else:
            e = _lisser(((avant - apres) ** 2).sum(0, keepdim=True), m, max(2 * haut, FENETRE_MM) / pas)
            s.append(par_cellule(0.5 * (0.5 * torch.log(e.clamp_min(0) + PLANCHER) - 0.5 * math.log(PLANCHER))))
        avant = apres
    return torch.cat([*s, par_cellule(rel[2:]), d["x"][I_COS].to(dev).float()[None]]).T.cpu().numpy(), pas


def voisins(a, b, cote):
    """Pour chaque cellule de `a`, la cellule de `b` au même point de la surface, ou -1. `cote` : la plus grande des deux tailles de cellule, en mm."""
    dist, i = b["arbre"].query(a["P"], distance_upper_bound=1.5 * cote)
    vu = np.isfinite(dist)
    i = np.where(vu, i, 0)
    return np.where(vu & ((a["N"] * b["N"][i]).sum(1) > 0.7), i, -1).astype(np.int32)


def preparer(ds, noms, dev="cpu", depuis_toutes=True):
    """Tout ce qu'il faut pour choisir une vue de face, sans la choisir. `depuis_toutes` : non pour des photos, où seule la première vue est à lire."""
    V, z = [], {"noms": np.array(noms)}
    for k, d in enumerate(ds):
        b, pas = bandes(d, dev)
        P = d["P"].float().numpy()
        V.append({"P": P, "N": d["N"].float().numpy(), "arbre": cKDTree(P), "cote": pas * d["q"]})
        z[f"b{k}"], z[f"pas{k}"] = b.astype(np.float16), np.array(pas)
    for j in range(len(V) if depuis_toutes else 1):
        for k in range(len(V)):
            if j != k:
                z[f"i{j}_{k}"] = voisins(V[j], V[k], max(V[j]["cote"], V[k]["cote"]))
    return z


def composer(z, j, permis):
    """Canaux [N_FACE, Nc] de la vue `j`, dans l'ordre de son masque. `permis` : les autres vues qu'elle a le droit de consulter."""
    b = z[f"b{j}"].astype(np.float32)
    sien, cos = b[:, -1].copy(), b[:, -1].copy()
    pas = np.full(len(b), float(z[f"pas{j}"]), np.float32)
    b = b.copy()
    for k in permis:
        if k == j:
            continue
        i = z[f"i{j}_{k}"]
        autre = z[f"b{k}"].astype(np.float32)
        mieux = (i >= 0) & (autre[np.maximum(i, 0), -1] > cos)
        b[mieux], cos[mieux], pas[mieux] = autre[i[mieux]], autre[i[mieux], -1], float(z[f"pas{k}"])
    return torch.from_numpy(np.c_[b[:, :-1], cos, cos - sien, np.log(pas / 0.3)].T.astype(np.float32))


def ranger(chemin):
    """Scène ou cas d'un raster, et sa vue : `01234_7` ou `moka_pot_d8_p00_v8__3`."""
    s = Path(chemin).stem
    return tuple(s.rsplit("__", 1) if "__" in s else s.rsplit("_", 1))


def lire(faces, chemin):
    """Le fichier de la scène d'un raster, et le rang de sa vue."""
    scene, vue = ranger(chemin)
    with np.load(Path(faces) / f"{scene}.npz") as f:
        z = {k: f[k] for k in f.files}
    return z, list(z["noms"]).index(vue)


def charger(chemins, faces, graine=None):
    """Lectures d'une même scène (tassées ou non) avec leur relief de face (`face`). À l'entraînement, `graine` tire les vues consultées : jamais plus que
    de photos lues, et aucune une fois sur cinq. À la lecture, toutes celles qui existent dans cette limite."""
    ds, h = [lire_lecture(f) for f in chemins], random.Random(graine)
    for f, d in zip(chemins, ds):
        z, j = lire(faces, f)
        assert len(z[f"b{j}"]) == len(d["P"]), f"{f} : le relief de face vient d'une autre lecture ({faces})"
        autres = [k for k in range(len(z["noms"])) if k != j]
        # une photo réelle lit les huit du cas : sans leurs rasters (`labo.refs --rangs 1,... --seules`), le réseau verrait moins sans le dire
        assert "__" not in Path(f).stem or len(autres) >= d["vues"] - 1, f"{f} : {len(autres)} autres photos pour {d['vues'] - 1} attendues"
        n = min(len(autres), d["vues"] - 1)
        if graine is not None:
            n = 0 if n < 1 or h.random() < 0.2 else h.randint(1, n)
            autres = h.sample(autres, n)
        d["face"] = composer(z, j, autres[:n])
    return ds


def scenes(rasters, photos=False):
    s = {}
    for f in sorted(Path(rasters).glob("*__*.pt" if photos else "*_*.pt")):
        s.setdefault(ranger(f)[0], []).append(f)
    return s


def verifier(rasters, faces, photos=False):
    """Scènes sans fichier de relief de face, ou dont une vue y manque."""
    manque = []
    for n, fs in scenes(rasters, photos).items():
        f = Path(faces) / f"{n}.npz"
        if not f.exists():
            manque.append(n)
            continue
        with np.load(f) as z:
            if {ranger(x)[1] for x in fs} - set(z["noms"].tolist()):
                manque.append(n)
    return manque


def principal(a):
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    a.faces.mkdir(parents=True, exist_ok=True)
    tout = scenes(a.rasters, a.photos)
    faire = {n: tout[n] for n in verifier(a.rasters, a.faces, a.photos)}  # un fichier fait avant l'arrivée d'une vue se refait
    t0, seules = time.time(), sum(len(fs) < 2 for fs in tout.values())
    print(len(tout), "scènes,", len(faire), "à faire,", seules, "avec une seule vue lue, donc sans autre photo à consulter", flush=True)

    def un(x):
        n, fs = x
        z = preparer([lire_lecture(f) for f in fs], [ranger(f)[1] for f in fs], dev, not a.photos)
        tmp = a.faces / f"{n}.tmp"
        with open(tmp, "wb") as f:
            np.savez(f, **z)
        tmp.replace(a.faces / f"{n}.npz")

    with ThreadPoolExecutor(a.fils) as ex:
        for i, _ in enumerate(ex.map(un, faire.items()), 1):
            if i % 100 == 0 or i == len(faire):
                print(f"{i} en {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("rasters", type=Path)
    p.add_argument("faces", type=Path)
    p.add_argument("--photos", action="store_true")
    p.add_argument("--fils", type=int, default=12)
    principal(p.parse_args())
