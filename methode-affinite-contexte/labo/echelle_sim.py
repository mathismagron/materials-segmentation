"""Quelle taille de lecture croire selon l'épaisseur de la pièce ? Banc simulé seulement. Aire sous la courbe par niveau et par épaisseur vraie."""

import sys

from scipy import ndimage

from labo.pyramide import *
from labo.sim import SIM, lire_scene

BORNES = [0, 4, 8, 16, 32, 1000]


def epaisseur(carte):
    """Épaisseur locale de la matière en cellules : deux fois la plus grande distance au bord dans un voisinage, par matière."""
    s = np.zeros(carte.shape, np.float32)
    for k in np.unique(carte[carte >= 0]):
        d = ndimage.distance_transform_edt(np.pad(carte == k, 1))[1:-1, 1:-1]
        s = np.where(carte == k, 2 * ndimage.maximum_filter(d, 9), s)
    return s


def rang(a, b):
    """Aire sous la courbe : part des tirages où un score de `a` dépasse un score de `b`."""
    h = np.random.default_rng(0)
    x, y = a[h.integers(len(a), size=20000)], b[h.integers(len(b), size=20000)]
    return float((x > y).mean() + 0.5 * (x == y).mean())


def un(chemin, n):
    la, ia, nc = reprendre(chemin)
    r, e, _ = lire_scene(n)
    m = r.masque.numpy() > 0
    carte = np.full(m.shape, -1)
    carte[m] = e
    ep = epaisseur(carte)[m][ia]
    t = e[ia]
    if len(np.unique(t[t >= 0])) < 2:
        return []
    niv = {k: a.numpy() for k, (a, _) in par_niveau(la, len(ia)).items()}
    vu = par_niveau(la, len(ia))["tuiles"][1].numpy()
    s = []
    for a, b in zip(BORNES, BORNES[1:]):
        c = (ep >= a) & (ep < b) & (t >= 0)
        if c.sum() < 15:
            continue
        i, j = np.nonzero(vu & c[:, None] & (t >= 0)[None] & ~np.eye(len(t), dtype=bool))
        meme = t[i] == t[j]
        if meme.sum() < 50 or (~meme).sum() < 50:
            continue
        s.append((a, *[rang(niv[k][i, j][meme], niv[k][i, j][~meme]) for k in ("entier", "gros", "tuiles")]))
    return s


if __name__ == "__main__":
    d = SIM / f"lectures_{sys.argv[1]}"
    R = [x for l in paralleles(un, [(f, int(f.stem)) for f in sorted(d.glob("*.pt"))], 6) for x in l]
    for a, b in zip(BORNES, BORNES[1:]):
        x = np.array([l[1:] for l in R if l[0] == a])
        if len(x):
            print(f"épaisseur {a:2d} à {b:4d} cellules : {len(x):2d} scènes, entier {x[:, 0].mean():.3f} gros {x[:, 1].mean():.3f} tuiles {x[:, 2].mean():.3f}"
                  f" | tuiles meilleures que entier : {(x[:, 2] > x[:, 0]).mean():.2f}")
