"""E040 : l'objet vu depuis plusieurs poses de référence, posé côte à côte dans une même scène, lu en un seul passage."""

import sys
import time

import torch.nn.functional as F

from labo.commun import *
from labo.relire import *
from affinite_contexte.modele import N_ENTREE, reduire
from affinite_contexte.partition import affinites


def assembler(rasters, cote=COTE):
    """Rasters ramenés chacun à `cote` cellules, posés côte à côte et recentrés ensemble. Rend la scène et, pour chaque vue, la place de
    chacune de ses cellules d'origine dans la scène."""
    rs, fs = [], []
    for r in rasters:
        f = max(1, -(-max(r.masque.shape) // cote))
        rs.append(reduire(r, f))
        fs.append(f)
    q = max(r.q for r in rs)
    H = max(r.x.shape[1] for r in rs)
    rel = lambda r: F.interpolate(r.relief[None], scale_factor=q // r.q, mode="nearest")[0] if r.q != q else r.relief
    mpx = lambda r: F.interpolate(r.masque_px[None, None], scale_factor=q // r.q, mode="nearest")[0, 0] if r.q != q else r.masque_px
    assert all(q % r.q == 0 for r in rs)
    colle = lambda ts, k: torch.cat([F.pad(t, (0, 4 * k, 0, H * k - t.shape[-2])) for t in ts], -1)
    x, m = colle([r.x for r in rs], 1), colle([r.masque for r in rs], 1)
    # centrage commun des canaux fins et de la couleur, position propre à chaque vue
    xs = x[:, m > 0].T
    position = xs[:, I_POSITION:I_POSITION + 3].clone()
    xs = recentrer(xs)
    xs[:, I_POSITION:I_POSITION + 3] = position
    x = torch.zeros_like(x)
    x[:, m > 0] = xs.T
    scene = Rasters(x, colle([rel(r) for r in rs], q), m, colle([mpx(r) for r in rs], q), q)
    places, debut, W_ = [], 0, x.shape[2]
    for r0, r, f in zip(rasters, rs, fs):
        i, j = torch.nonzero(r0.masque > 0, as_tuple=True)
        places.append((i // f) * W_ + j // f + debut)
        debut += r.x.shape[2] + 4
    return scene, places


@torch.no_grad()
def lire_ensemble(res, rasters, essais=8, debut=0):
    """`z` [essais, cellules, D] de la première vue, puis des autres."""
    scene, places = assembler(rasters)
    rang = torch.full((scene.masque.numel(),), -1)
    rang[scene.masque.flatten() > 0] = torch.arange(int((scene.masque > 0).sum()))
    s = plongements(res, scene, essais, debut=debut)
    z, b = torch.stack([a for a, _ in s]), [float(c) for _, c in s]
    return [z[:, rang[p]] for p in places], b


def decider(z, b, d=0.5):
    """Note aux appuis de la première vue, puis partition cherchée sur les appuis de toutes les vues."""
    n = z[0].shape[1]
    ia = affinites([(z[0][0], torch.tensor(b[0]))])[0]
    e1 = actuelle(cotes(z[0][:, ia], b), n, (d,))[0]
    h = np.random.default_rng(1)
    autres = [x[:, h.permutation(x.shape[1])[:1500]] for x in z[1:]]
    if not autres:
        return ia.numpy(), e1, e1
    zz = torch.cat([z[0][:, ia], *autres], 1)
    e2 = actuelle(cotes(zz, b), sum(x.shape[1] for x in z), (d,))[0][:len(ia)]
    return ia.numpy(), e1, e2


if __name__ == "__main__":
    res, T = reseau(), {}
    for o, p in (("s04_facettes", 50), ("s04_facettes", 60), ("moka_pot", 0), ("moka_pot", 50), ("moka_pot", 60), ("s07_bol", 0), ("s07_bol", 50),
                 ("s01_sphere_coupee", 40), ("s02b_tache_10", 0), ("s02b_tache_10", 10)):
        t = time.time()
        noms = [cas(o, q)[0] for q in (p, (p + 20) % 70, (p + 40) % 70)]
        rs = [raster(n) for n in noms]
        ligne_ = []
        for groupe in (rs[:1], rs[:2], rs):
            z, b = lire_ensemble(res, groupe)
            ia, e1, e2 = decider(z, b)
            v = verites()[noms[0]][ia]
            ligne_ += [noter(e1, v), noter(e2, v)]
        T[noms[0]] = ligne_
        print(f"{noms[0]:28s}", " ".join(f"{x:.2f}" for x in ligne_), f"{time.time() - t:.0f} s", flush=True)
    print("moyenne: seule, seule, 2 vues (vue, union), 3 vues (vue, union)", np.mean(list(T.values()), 0).round(3))
