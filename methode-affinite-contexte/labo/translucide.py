"""E185 : le relief fin vu dans le rouge, comparé au même relief vu dans le bleu. Une matière translucide efface davantage le relief dans le rouge, qui entre plus loin.

    python -m labo.translucide juger <fenêtres de labo.fenetres> [--objets a,b] [--json r.json]      # sur les matières annotées : le gain, son écart d'un endroit à l'autre
    python -m labo.translucide decrire <pièces> <sortie> --reglages r.json --objets a,b [--fils 4]   # entre les pièces d'une carte, sans vérité : un avis pour `labo.reunir --plus`

À chaque pixel, stéréophotométrie séparée en rouge, vert et bleu, avec les mêmes lampes, reflets écartés (Ma et al. 2007, « Rapid acquisition of specular and diffuse normal maps », Zhu et al. 2013, « Estimating diffusion parameters from
polarized spherical gradient illumination »). Le relief est la normale moins sa moyenne à 0,9 mm. Gain = (rouge . vert) / (bleu . vert), sommés sur les pixels d'une pièce : le vert sert d'instrument, donc le bruit propre au rouge ou au bleu ne
biaise pas le rapport. Forme, éclairage et flou de l'optique s'y annulent.

Garde : un reflet blanc sur une matière teintée change aussi le rapport (sur l'assiette émaillée il va de 0,53 à 1,25 selon le décor). Pour `juger`, deux pièces ne se comparent que si leur teinte diffuse est voisine.
Pour `decrire`, l'écart de teinte s'ajoute à l'erreur. L'avis est le logarithme du rapport de deux chances : l'écart de gain vient-il d'une seule matière, ou de deux ? Trois choses le règlent, apprises sur les objets annotés autres que
celui qu'on lit, et jamais sur `sneakers` : l'écart ordinaire d'un endroit à l'autre, l'effet de la teinte, l'écart entre deux matières. Il est borné entre -4 et 0 : il ne sait que séparer.
"""

import argparse
import json
from itertools import combinations
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

FIN, LARGE = 0.3, 0.9  # mm : flou qui retire le bruit, flou qui retire la forme
MIROIR = 22  # degrés autour du reflet où une lampe ne sert pas
TEINTE, PLANCHER = float(np.log(1.13)), 0.04  # écart de teinte admis, écart ordinaire du gain d'un endroit à l'autre d'une même matière


def resoudre(W, l, Y):
    """Moindres carrés pesés par pixel : `W`, `Y` [n, L, C, C], `l` [n, L, 3]. Rend albédo x normale [n, C, C, 3]."""
    A = torch.einsum("nlyx,nla,nlb->nyxab", W, l, l) + 1e-3 * torch.eye(3)
    return torch.linalg.solve(A, torch.einsum("nlyx,nla,nlyx->nyxa", W, l, Y).unsqueeze(-1))[..., 0]


def flou(x, m, sigma):
    """Moyenne gaussienne sur les pixels gardés. `x` [n, K, C, C], `m` [n, C, C]. Rend aussi la part de la gaussienne qui tombe sur eux."""
    r = max(1, int(np.ceil(3 * sigma)))
    k = torch.exp(-0.5 * (torch.arange(-r, r + 1).float() / max(sigma, 1e-3)) ** 2)
    k /= k.sum()
    def f(t):
        s = t.shape
        t = F.pad(t.reshape(-1, 1, *s[-2:]), (r, r, r, r))
        return F.conv2d(F.conv2d(t, k.view(1, 1, 1, -1)), k.view(1, 1, -1, 1)).view(s)
    p = f(m[:, None].float())
    return f(x * m[:, None]) / p.clamp_min(1e-3), p[:, 0]


@torch.no_grad()
def cumuls(I, ok, pur, l, v, mm):
    """Par fenêtre : [rouge.vert, bleu.vert, vert.vert, pixels, teinte (log R/V), teinte (log B/V)]. `I` [n, L, 3, C, C]."""
    g, W = I.mean(2), ok.float()
    h = F.normalize(l + v[:, None], dim=-1)
    for _ in range(5):
        b = resoudre(W, l, g)
        n = F.normalize(b, dim=-1)
        attendu, nl, nh = (torch.einsum("nla,nyxa->nlyx", x, y) for x, y in ((l, b), (l, n), (h, n)))
        W = (ok & (nl > 0.15) & (g > 0.6 * attendu) & (g < 1.5 * attendu) & (nh < np.cos(np.radians(MIROIR)))).float()
    bon = pur & (W.sum(1) >= 8)
    B = torch.stack([resoudre(W, l, I[:, :, c]) for c in range(3)], 1)  # [n, 3 couleurs, C, C, 3]
    a = B.norm(dim=-1)
    bon &= (a > 1e-4).all(1) & torch.isfinite(a).all(1)
    N = (B / a.clamp_min(1e-6)[..., None]).permute(0, 1, 4, 2, 3).flatten(1, 2).nan_to_num()
    (fin, _), (large, plein) = flou(N, bon, FIN / mm), flou(N, bon, LARGE / mm)
    q = (bon & (plein > 0.6)).float()
    H = ((fin - large) * q[:, None]).view(len(I), 3, 3, *I.shape[-2:])
    s = lambda x, y: (H[:, x] * H[:, y]).sum((1, 2, 3))
    t = (a * bon[:, None]).sum((2, 3)) / bon.sum((1, 2)).clamp_min(1)[:, None]
    return torch.stack([s(0, 1), s(2, 1), s(1, 1), q.sum((1, 2)), torch.log(t[:, 0] / t[:, 1]), torch.log(t[:, 2] / t[:, 1])], 1)


def du_banc(b, bloc=100):
    R = []
    for a in range(0, len(b), bloc):
        s = slice(a, a + bloc)
        R.append(cumuls(*(torch.as_tensor(np.asarray(x)).float() for x in (b.I[s],)), torch.as_tensor(b.valides(s)), torch.as_tensor(b.pur[s]).bool(), torch.as_tensor(b.l[s]).float(), torch.as_tensor(b.v[s]).float(), b.mm))
    return torch.cat(R).numpy()


def gains(T, g, mini=6, force=0.006):
    """{pièce: (log du gain, erreur, teinte R/V, teinte B/V)}. Erreur : le même calcul sans une fenêtre à la fois. Une pièce au relief trop faible se tait."""
    R = {}
    for k in np.unique(g[g >= 0]):
        t = T[(g == k) & np.isfinite(T).all(1) & (T[:, 3] > 60)]
        if len(t) < mini or np.sqrt(max(t[:, 2].sum(), 0) / t[:, 3].sum()) < force or (t[:, :2].sum(0) <= 0).any():
            continue
        s = t[:, :2].sum(0)
        sans = (s - t[:, :2]).clip(1e-9)
        x = np.log(sans[:, 0] / sans[:, 1])
        R[int(k)] = (float(np.log(s[0] / s[1])), float(np.sqrt((len(t) - 1) / len(t) * ((x - x.mean()) ** 2).sum())), *np.average(t[:, 4:6], axis=0, weights=t[:, 3]))
    return R


def ecart(a, b):
    """Écart entre deux pièces en nombre d'erreurs, ou rien si leur teinte interdit de les comparer."""
    if max(abs(a[2] - b[2]), abs(a[3] - b[3])) > TEINTE:
        return None
    return abs(a[0] - b[0]) / np.sqrt(a[1] ** 2 + b[1] ** 2 + PLANCHER**2)


def variance(a, b, k):
    """Ce que l'erreur de lecture et l'écart de teinte expliquent de l'écart entre deux gains."""
    return a[1] ** 2 + b[1] ** 2 + k**2 * ((a[2] - b[2]) ** 2 + (a[3] - b[3]) ** 2)


def regler(S, sauf=()):
    """(écarts ordinaires d'un endroit à l'autre d'une matière, un par objet, effet de la teinte, écart entre matières), sur les objets de `juger` autres que `sauf`.

    Les deux premiers au plus vraisemblable, chaque objet pesant pareil. Le dernier est l'écart-type des gains moyens de toutes les matières : dans un même objet, deux matières ont presque toujours des teintes trop différentes pour l'apprendre."""
    from scipy.optimize import minimize_scalar

    memes, moyens = [], []
    for o, r in S.items():
        if o in sauf:
            continue
        P = list(r["pieces"].values())
        memes.append([(np.array(a[1:]), np.array(b[1:])) for a, b in combinations(P, 2) if a[0] == b[0]])
        moyens += [np.mean([x[1] for x in P if x[0] == m]) for m in {x[0] for x in P}]
    def un(C, k):
        d, v = np.array([(a[0] - b[0]) ** 2 for a, b in C]), np.array([variance(a, b, k) for a, b in C])
        r = minimize_scalar(lambda x: float((d / (w := v + 2 * np.exp(2 * x)) + np.log(w)).mean()), bounds=(np.log(0.005), np.log(0.5)), method="bounded")
        return r.fun, float(np.exp(r.x))
    k = float(np.exp(minimize_scalar(lambda x: sum(un(C, np.exp(x))[0] for C in memes), bounds=(np.log(0.01), np.log(2)), method="bounded").x))
    return [un(C, k)[1] for C in memes], k, float(np.std(moyens))


def avis(a, b, s, k, t, bas=-4.0):
    """Cote « une seule matière » contre « deux matières », de `bas` à 0. On ne sait pas si l'objet lu varie peu ou beaucoup d'un endroit à l'autre : les deux chances sont des moyennes sur les écarts `s` des objets connus."""
    v, d = variance(a, b, k) + 2 * np.square(s), (a[0] - b[0]) ** 2
    chance = lambda v: (np.exp(-0.5 * d / v) / np.sqrt(v)).mean()
    return float(np.clip(np.log(chance(v) + 1e-30) - np.log(chance(v + 2 * t**2) + 1e-30), bas, 0))


def cumuls_de_vue(tache):
    from labo.fenetres import COTE, fenetres_de_pieces

    F, _ = fenetres_de_pieces(tache)
    if F is None:
        return None
    I = torch.as_tensor(F["I"]).float()
    ok = torch.as_tensor(np.unpackbits(F["ok"], axis=1, count=I.shape[1] * COTE**2).reshape(len(I), I.shape[1], COTE, COTE).astype(bool))
    v = [torch.as_tensor(F[k]).float() for k in ("l", "v")]
    return np.concatenate([cumuls(I[a:a + 64], ok[a:a + 64], torch.as_tensor(F["pur"][a:a + 64]), v[0][a:a + 64], v[1][a:a + 64], float(F["mm"])).numpy() for a in range(0, len(I), 64)]), F["m"] - 1


def decrire(a):
    from concurrent.futures import ProcessPoolExecutor

    from labo.trame import empreinte

    S = json.loads(a.reglages.read_text(encoding="utf-8"))
    assert "sneakers" not in S, "sneakers ne règle rien"
    a.sortie.mkdir(parents=True, exist_ok=True)
    for o in a.objets:
        d = a.pieces / o / "3d"
        with np.load(d / f"{o}_surface.npz") as z:
            l = z["matiere"].astype(np.int64)
        with ProcessPoolExecutor(a.fils) as ex:
            L = [r for r in ex.map(cumuls_de_vue, [(o, f, a.par) for f in sorted(d.glob(f"{o}_*_v8.npz"))]) if r is not None]
        G, reglages, K = gains(np.concatenate([x for x, _ in L]), np.concatenate([m for _, m in L])), regler(S, (o,)), int(l.max()) + 1
        cote, sure = np.zeros((K, K)), np.zeros((K, K))
        for i, j in combinations(G, 2):
            cote[i, j] = cote[j, i] = avis(G[i], G[j], *reglages)
            sure[i, j] = sure[j, i] = 1
        np.savez(a.sortie / f"{o}.npz", cote=cote, sure=sure, pieces=empreinte(l), gains=np.array([[k, *v] for k, v in G.items()]))
        n = np.bincount(l, minlength=K)
        print(f"{o:16s} {len(G):3d} pièces lues sur {K}, {n[list(G)].sum() / len(l):4.0%} de la surface, teinte {reglages[1]:.2f}, entre matières {reglages[2]:.3f}, {int((np.triu(cote) < -1).sum())} couples sous -1", flush=True)


def principal(argv=None):
    from labo.examen import morceaux
    from labo.fenetres import Banc

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    q = s.add_parser("juger")
    q.add_argument("fenetres", type=Path)
    q.add_argument("--objets", type=lambda x: x.split(","), default=["sneakers", "Shoe", "Moulage", "moka_pot", "minotaur", "buddha", "plate"])
    q.add_argument("--json", type=Path)
    q = s.add_parser("decrire")
    q.add_argument("pieces", type=Path)
    q.add_argument("sortie", type=Path)
    q.add_argument("--reglages", type=Path, required=True, help="le json de `juger`, sans sneakers")
    q.add_argument("--objets", type=lambda x: x.split(","), required=True)
    q.add_argument("--par", type=int, default=8, help="fenêtres par pièce et par vue")
    q.add_argument("--fils", type=int, default=4)
    a = p.parse_args(argv)
    assert "straw_hat" not in a.objets, "straw_hat ne se lit pas ici"
    if a.commande == "decrire":
        return decrire(a)
    S = {}
    for o in a.objets:
        b = Banc(a.fenetres, o)
        g = morceaux(b)
        G = gains(du_banc(b), g)
        de = {k: b.noms[int(b.m[g == k][0])] for k in G}
        print(f"\n{o}, {b.mm:.2f} mm par pixel, {len(G)} morceaux lus sur {len(np.unique(g))}")
        for m in dict.fromkeys(de.values()):
            x = np.array([G[k] for k in G if de[k] == m])
            print(f"  {m[:28]:28s} {len(x):2d} morceaux, gain {np.exp(x[:, 0].mean()):.2f}, écart entre morceaux {x[:, 0].std():.3f}, erreur {np.median(x[:, 1]):.3f}, teinte {x[:, 2].mean():+.2f} {x[:, 3].mean():+.2f}")
        C = {}
        for i, j in combinations(G, 2):
            C.setdefault(tuple(sorted((de[i], de[j]))), []).append(ecart(G[i], G[j]))
        meme = [x for (u, w), L in C.items() if u == w for x in L]
        dits = [x for x in meme if x is not None]
        print(f"  même matière : {len(dits)} couples comparés sur {len(meme)}, {np.mean(np.array(dits) > 3) if dits else np.nan:.1%} au-delà de 3 erreurs")
        for (u, w), L in sorted(C.items()):
            d = np.array([x for x in L if x is not None])
            if u != w and len(d):
                print(f"    {u[:24]:24s} / {w[:24]:24s} {len(d):3d} sur {len(L):3d}, médiane {np.median(d):4.1f} erreurs, {np.mean(d > 3):4.0%} au-delà de 3", flush=True)
        S[o] = {"pieces": {str(k): [de[k], *G[k]] for k in G}, "meme": dits, "couples": {f"{u} / {w}": [x for x in L if x is not None] for (u, w), L in C.items() if u != w}}
    if a.json:
        a.json.write_text(json.dumps(S, indent=1, ensure_ascii=False, default=float), encoding="utf-8")


if __name__ == "__main__":
    principal()
