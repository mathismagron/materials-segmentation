"""E196 : ce que la lumière fait au miroir attendu, en unités absolues. Une idée d'Astra (2026-12-31).

    python -m labo.miroir decrire <pièces> <mesures> --objets a,b [--fils 4]             # par pièce : la réponse au miroir, sans vérité
    python -m labo.miroir avis <mesures> <verites.json> <sortie>                          # cote entre pièces, réglée sur les autres objets : un avis pour `labo.reunir --plus`

Sous la lampe j, un point renvoie y_j = l_j . (albédo x normale) + reflet. Changer la teinture d'une matière ne change que le premier terme, qui vit dans l'espace des trois composantes de l_j. On retire donc de y tout ce que ces trois
directions et une constante peuvent expliquer, on retire la même chose du motif attendu au miroir t_j = exp(-a_j² / 2 (5 degrés)²), où a_j est l'angle entre la normale du maillage et le demi-vecteur, et on projette : A = <Pt, Py> / |Pt|².
Aucune division par la clarté : un même cuir rouge ou noir garde son reflet, et le même reflet ne compte pas dix fois plus sur le noir (défaut d'E179). Une pièce que les lampes ne voient jamais près du miroir se tait.
"""

import argparse
import json
from itertools import combinations
from pathlib import Path

import numpy as np
import torch

LARGE, PRES, COS_LAMPE, COS_VUE, LAMPES = 5.0, 7.0, 0.35, 0.6, 14  # degrés du motif, lampe la plus proche du miroir, inclinaisons admises, lampes utiles
ECHELLE, BORNES = 0.05, (-4.0, 2.0)


def reponse(y, ok, l, v):
    """A et son support |Pt|² par fenêtre. `y` [n, L] réflectance (photo / éclairement, sans le cosinus), `ok` [n, L], `l` [n, L, 3] et `v` [n, 3] dans le repère tangent (normale sur z)."""
    h = l + v[:, None]
    a = torch.rad2deg(torch.acos((h[..., 2] / h.norm(dim=-1)).clamp(-1, 1)))
    ok = ok & (l[..., 2] > COS_LAMPE)
    t = torch.exp(-(a**2) / (2 * LARGE**2))
    X = torch.cat([l, torch.ones_like(t)[..., None]], -1) * ok[..., None]
    G = torch.linalg.inv(X.transpose(1, 2) @ X + 1e-5 * torch.eye(4, dtype=X.dtype))
    P = lambda s: s * ok - (X @ (G @ (X.transpose(1, 2) @ (s * ok)[..., None])))[..., 0]
    pt = P(t)
    support = (pt**2).sum(1)
    bon = (ok.sum(1) >= LAMPES) & (v[:, 2] > COS_VUE) & (torch.where(ok, a, 180.0).amin(1) < PRES) & (support > 0.02)
    return (pt * P(y)).sum(1) / support.clamp_min(1e-3), torch.where(bon, support, 0.0)


def d_une_vue(tache):
    """Par fenêtre d'une vue : pièce, vue, A, support, clarté."""
    from labo.fenetres import COTE, fenetres_de_pieces

    F, pose = fenetres_de_pieces(tache)
    if F is None:
        return None
    I, L = torch.as_tensor(F["I"]).double().mean(2), F["I"].shape[1]
    ok = torch.as_tensor(np.unpackbits(F["ok"], axis=1, count=L * COTE**2).reshape(len(I), L, COTE, COTE).astype(bool)) & torch.as_tensor(F["pur"])[:, None]
    n, plein = ok.sum((2, 3)), torch.as_tensor(F["pur"]).sum((1, 2))[:, None]
    y = (I * ok).sum((2, 3)) / n.clamp_min(1)
    A, s = reponse(y, n > 0.8 * plein, torch.as_tensor(F["l"]).double(), torch.as_tensor(F["v"]).double())
    clair = (y * (n > 0)).sum(1) / (torch.as_tensor(F["l"]).double()[..., 2].clamp_min(0.05) * (n > 0)).sum(1).clamp_min(1e-6)
    return np.stack([F["m"].astype(float) - 1, np.full(len(I), float(pose)), A.numpy(), s.numpy(), clair.numpy()], 1)


def par_piece(T, mini=4):
    """{pièce: (z, erreur, vues)} : z = asinh(A / 0,05), médiane des vues, erreur par la dispersion entre vues. Il faut deux vues ou quatre fenêtres."""
    R = {}
    for k in np.unique(T[:, 0]):
        t = T[(T[:, 0] == k) & (T[:, 3] > 0)]
        if len(t) < mini:
            continue
        z = np.arcsinh(t[:, 2] / ECHELLE)
        V = np.array([np.median(z[t[:, 1] == p]) for p in np.unique(t[:, 1])])
        R[int(k)] = (float(np.median(z)), float(1.25 * (np.std(V if len(V) > 1 else z) + 0.05) / np.sqrt(max(len(V), 1))), len(V))
    return R


def couples(P):
    """[(écart, erreur, même matière, poids)] entre pièces d'un objet. Chaque couple de matières pèse pareil, le même et l'autre aussi."""
    L = [(abs(a[1] - b[1]), np.hypot(a[2], b[2]), a[0] == b[0], tuple(sorted((a[0], b[0])))) for a, b in combinations(P, 2)]
    if not L:
        return np.zeros((0, 4))
    n = {}
    for *_, c in L:
        n[c] = n.get(c, 0) + 1
    memes = sum(c[0] == c[1] for c in n)
    return np.array([(d, e, m, 1 / n[c] / (memes if m else len(n) - memes)) for d, e, m, c in L], float)


def traits(d, e):
    u = d / np.sqrt(e**2 + 0.15**2)
    return np.stack([np.ones_like(d), np.log1p(u), d, d**2 / (1 + d)], 1)


def regler(V, sauf=()):
    """Régression logistique, « même matière » contre « autre », sur les objets annotés autres que `sauf`. `V` : {objet: {pièce: [matière, z, erreur]}}."""
    from scipy.optimize import minimize

    C = [couples(list(p.values())) for o, p in V.items() if o not in sauf]
    C = np.concatenate([c for c in C if len(c) and 0 < c[:, 2].mean() < 1])
    X, y, w = traits(C[:, 0], C[:, 1]), C[:, 2] * 2 - 1, C[:, 3] / C[:, 3].sum()
    f = lambda b: float((w * np.logaddexp(0, -y * (X @ b))).sum() + 1e-3 * (b[1:] ** 2).sum())
    return minimize(f, np.zeros(X.shape[1]), method="BFGS").x


def cote(d, e, b):
    return np.clip(traits(np.asarray(d, float), np.asarray(e, float)) @ b, *BORNES)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    q = s.add_parser("decrire")
    q.add_argument("pieces", type=Path)
    q.add_argument("mesures", type=Path)
    q.add_argument("--objets", type=lambda x: x.split(","), required=True)
    q.add_argument("--par", type=int, default=12)
    q.add_argument("--fils", type=int, default=4)
    q = s.add_parser("avis")
    q.add_argument("mesures", type=Path)
    q.add_argument("verites", type=Path, help="{objet: {pièce: matière}}, pour régler sur les autres objets. `sneakers` n'y règle rien")
    q.add_argument("sortie", type=Path)
    a = p.parse_args(argv)
    if a.commande == "decrire":
        from concurrent.futures import ProcessPoolExecutor

        from labo.trame import empreinte

        assert "straw_hat" not in a.objets, "straw_hat ne se lit pas ici"
        a.mesures.mkdir(parents=True, exist_ok=True)
        for o in a.objets:
            d = a.pieces / o / "3d"
            with np.load(d / f"{o}_surface.npz") as z:
                l = z["matiere"].astype(np.int64)
            with ProcessPoolExecutor(a.fils) as ex:
                T = np.concatenate([r for r in ex.map(d_une_vue, [(o, f, a.par) for f in sorted(d.glob(f"{o}_*_v8.npz"))]) if r is not None])
            np.savez(a.mesures / f"{o}.npz", fenetres=T, pieces=empreinte(l), combien=int(l.max()) + 1)
            G, n = par_piece(T), np.bincount(l, minlength=int(l.max()) + 1)
            print(f"{o:16s} {len(G):3d} pièces lues sur {len(n)}, {n[list(G)].sum() / len(l):4.0%} de la surface, erreur médiane {np.median([x[1] for x in G.values()]) if G else np.nan:.2f}", flush=True)
        return
    W = json.loads(a.verites.read_text(encoding="utf-8"))
    a.sortie.mkdir(parents=True, exist_ok=True)
    M = {f.stem: np.load(f) for f in sorted(a.mesures.glob("*.npz"))}
    G = {o: par_piece(z["fenetres"]) for o, z in M.items()}
    V = {o: {k: [W[o][str(k)], *x[:2]] for k, x in g.items() if str(k) in W.get(o, {})} for o, g in G.items() if o != "sneakers"}
    for o, z in M.items():
        K, b = int(z["combien"]), regler(V, (o,))
        c, sure = np.zeros((K, K)), np.zeros((K, K))
        for i, j in combinations(G[o], 2):
            c[i, j] = c[j, i] = cote(np.array([abs(G[o][i][0] - G[o][j][0])]), np.array([np.hypot(G[o][i][1], G[o][j][1])]), b)[0]
            sure[i, j] = sure[j, i] = 1
        np.savez(a.sortie / f"{o}.npz", cote=c, sure=sure, pieces=str(z["pieces"]), bornes=np.array(BORNES), z=np.array([[k, *v] for k, v in G[o].items()]))
        print(f"{o:16s} {len(G[o]):3d} pièces, cote à écart nul {cote([0], [0.1], b)[0]:+.2f}, à 0,5 {cote([0.5], [0.1], b)[0]:+.2f}, à 1 {cote([1], [0.1], b)[0]:+.2f}, à 2 {cote([2], [0.1], b)[0]:+.2f}", flush=True)


if __name__ == "__main__":
    principal()
