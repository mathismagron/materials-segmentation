"""E043 en simulation : la correction ne doit rien coûter à une scène saine, et réparer une scène où des LED sont masquées sans être signalées."""

import random
import sys

from labo.mesures import *
from labo.pyramide import *
from affinite_contexte.maillages import deballer
from affinite_contexte.modele import CELLULES_MIN
from affinite_contexte.simulateur import habiller


def masquer(lot, h):
    """Une à trois LED d'une autre vue, noircies d'un côté d'un plan passant près du centre, avec une pénombre. Les drapeaux ne changent pas."""
    Ya, pc = lot.Ya.clone(), lot.P[lot.rep]
    couples = [(v, j) for v in range(lot.oka.shape[1]) for j in range(lot.oka.shape[2]) if int(lot.oka[:, v, j].sum()) > 0.2 * len(pc)]
    for v, j in h.sample(couples, min(len(couples), h.randint(1, 3))):
        d = normer3([h.gauss(0, 1) for _ in range(3)])
        s = (pc - pc.mean(0)) @ d
        s = (s - s.median()) / s.std().clamp_min(1e-3) + h.uniform(-0.5, 0.5)
        Ya[:, v, j] *= torch.sigmoid(s / 0.05)[:, None]
    return replace(lot, Ya=Ya)


def normer3(x):
    x = torch.tensor(x)
    return x / x.norm()


if __name__ == "__main__":
    torch.set_num_threads(7)
    decors, res = torch.load(W / "essais/banque_mini/R176.pt", weights_only=False), reseau()
    noms, R = sorted(decors), []
    for n in range(int(sys.argv[1])):
        h = random.Random(4300 + n)
        lot, _, e = habiller(deballer(decors[noms[n % len(noms)]], "cpu"), 43000 + n, 8, photo=True, p_recolore=0.0)
        e = torch.where(torch.bincount(e)[e] < CELLULES_MIN, -1, e)
        sale = masquer(lot, h)
        l = []
        for x in (lot, sans_ombres(lot)[0], sale, sans_ombres(sale)[0]):
            r = rasteriser(x)
            o = torch.full(r.masque.shape, -1, dtype=torch.long)
            o[x.grille // x.W, x.grille % x.W] = torch.arange(len(x.grille))
            t = (e[o[r.masque > 0]] + 1).numpy()
            z, b = lire(res, r, 4)
            ia = appuis(len(t))
            l.append(noter(actuelle(cotes(z[:, ia], b), len(t))[0], t[ia]))
        R.append((len(torch.unique(e[e >= 0])), sans_ombres(lot)[1], *l))
        print(n, R[-1][0], f"retirées {R[-1][1]:.4f}", " ".join(f"{x:.2f}" for x in l), flush=True)
    A = np.array(R)
    for nom, s in (("toutes", A[:, 0] > 0), ("plusieurs matières", A[:, 0] > 1), ("homogènes", A[:, 0] == 1)):
        print(f"{nom:20s} {int(s.sum()):3d} saine {A[s, 2].mean():.3f} saine corrigée {A[s, 3].mean():.3f} masquée {A[s, 4].mean():.3f} masquée corrigée {A[s, 5].mean():.3f}")
