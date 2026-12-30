"""E180 : le dessin d'un tissu, lu dans son relief sans que sa clarté y change rien.

    python -m labo.signature apprendre <sortie.npz> --fonds <fonds de labo.lecteur> [--paquets 6]
    python -m labo.signature decrire <fenêtres de labo.fenetres pieces> <sortie> --objets a,b [--fils 6]

`signature` : vingt-deux nombres par fenêtre, sans apprentissage (écrits et contre-vérifiés par deux agents, 2026-12-30).
1. Les pentes du relief au pixel, tirées deux fois de deux moitiés mêlées des lampes. Leur produit n'a pas de bruit de lecture en moyenne.
2. Leur spectre, en tours par mm du plan tangent : l'inclinaison et la distance n'y changent rien.
3. Un tissu noir montre un relief plus fort et plus net que le même en clair, où la lumière rebondit entre les fils. C'est à peu près le même filtre dans toutes les directions. On divise donc par la moyenne sur chaque couronne de fréquence.
   Restent les directions (harmoniques 2, 4 et 6 par couronne), les creux et bosses du spectre, et la régularité (deux pics de la corrélation).
Sur `sneakers`, elle sépare daim et lacet, bande jaune et doublure, tige et talon, et laisse ensemble la doublure noire et la languette jaune, une même maille. Elle ne dit rien des plastiques lisses, ni à 0,5 mm par pixel.

L'échelle et le zéro (`Metrique`) s'apprennent sur des tissus mesurés, photographiés par `labo.lecteur`, jamais sur nos objets : une carte linéaire, une distance, un biais, comme les autres avis. Bornée comme la trame : elle sépare, elle ne réunit pas.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

COURONNES = np.array([0.4, 0.6, 0.8, 1.0, 1.25, 1.55])  # tours par mm
FLOU = 0.5  # écart-type du flou de la photo, en pixels, rendu au spectre
NOMS = [f"{a}{i}" for a in ("h2_", "h4_", "h6_") for i in range(5)] + [f"rad{i}" for i in range(5)] + ["pic", "pic_loin"]
PIXEL, RELIEF, SURES = 0.36, 1.0, 16  # silence : mm par pixel au plus, énergie du relief sur celle du bruit au moins, fenêtres qui donnent tout son poids à une pièce
BORNES = (-4.0, 0.0)
MOINS = 150  # pixels utiles d'une fenêtre


def lisser(x, px, s):
    from scipy.ndimage import gaussian_filter

    return gaussian_filter(np.where(px, x, 0), s, mode="constant") / np.maximum(gaussian_filter(px.astype(np.float32), s, mode="constant"), 1e-3)


def pentes(Y, w, l, assez):
    """Pentes par pixel, moindres carrés sur les lampes `w` qui l'éclairent."""
    A = np.einsum("lyx,li,lj->yxij", w, l, l) + 1e-3 * np.eye(3)
    n = np.linalg.solve(A, np.einsum("lyx,li->yxi", w * Y, l)[..., None])[..., 0]
    r = np.linalg.norm(n, axis=-1)
    N = n / np.maximum(r, 1e-6)[..., None]
    px = (w.sum(0) >= assez) & (r > 1e-4) & (N[..., 2] > 0.25)
    return np.where(px[..., None], -N[..., :2] / np.maximum(N[..., 2:], 0.25), 0).transpose(2, 0, 1), px


def signature(Y, ok, pur, l, v, J):
    """[24] : les 22 nombres de `NOMS`, le rapport du relief au bruit (log), et la taille d'un pixel en mm. NaN si trop peu de pixels ou de lampes. `Y` [L, C, C] : une clarté par pixel."""
    C = Y.shape[-1]
    vide = np.full(len(NOMS) + 2, np.nan)
    w = (ok & pur).astype(np.float32)
    rang = np.argsort(np.arctan2(l[:, 1], l[:, 0]))
    (g, pa), (k, pb) = (pentes(Y[x], w[x], l[x], 5) for x in (rang[::2], rang[1::2]))
    px = pa & pb & (w.sum(0) >= 9)
    if px.sum() < MOINS:
        return vide
    lourd = lambda x: np.clip(np.stack([x[0] - lisser(x[0], px, 3), x[1] - lisser(x[1], px, 3)]), -1.5, 1.5) * px
    g, k = lourd(g), lourd(k)
    relief, bruit = max((g * k).sum(0)[px].mean(), 1e-7), ((g - k) ** 2).sum(0)[px].mean() / 4
    M = 2 * C
    hann = np.outer(np.hanning(C + 2)[1:-1], np.hanning(C + 2)[1:-1])
    F = np.fft.fft2(np.concatenate([g, k]) * hann, (M, M))
    P = (F[0] * np.conj(F[2]) + F[1] * np.conj(F[3])).real
    ky, kx = np.meshgrid(np.fft.fftfreq(M), np.fft.fftfreq(M), indexing="ij")
    P = P * np.exp(4 * np.pi**2 * FLOU**2 * np.minimum(kx**2 + ky**2, 0.16))
    fx, fy = np.einsum("ji,jyx->iyx", np.linalg.inv(J), np.stack([kx, ky]))
    f, az = np.hypot(fx, fy), np.arctan2(fy, fx)
    lu = np.maximum(np.abs(kx), np.abs(ky)) < 0.45
    n = len(COURONNES) - 1
    H, m = np.zeros((3, n)), np.zeros(n)
    for i in range(n):
        o = lu & (f >= COURONNES[i]) & (f < COURONNES[i + 1])
        t = P[o].sum()
        m[i] = t / max(o.sum(), 1)
        if t > 0:
            H[:, i] = [min(abs((P[o] * np.exp(1j * q * az[o])).sum()) / t, 1) for q in (2, 4, 6)]
    c = 0.5 * (COURONNES[1:] + COURONNES[:-1])
    y = np.log(np.maximum(m, 0.02 * max(m.max(), 1e-12)))
    B = np.c_[np.ones(n), c**2]
    rad = y - B @ np.linalg.lstsq(B, y, rcond=None)[0]
    gain = np.exp(-0.5 * np.interp(f, c, y)) * lu * np.clip((f - 0.3) / 0.15, 0, 1) * np.clip((1.7 - f) / 0.2, 0, 1)
    A = np.fft.ifft2(P * gain**2).real
    q = np.fft.ifft2(np.abs(np.fft.fft2(hann * px, (M, M))) ** 2).real
    dy, dx = np.meshgrid(np.fft.fftfreq(M) * M, np.fft.fftfreq(M) * M, indexing="ij")
    ray = np.hypot(*np.einsum("ij,jyx->iyx", J, np.stack([dx, dy])))
    A = A / max(A[0, 0], 1e-12) * q[0, 0] / np.maximum(q, 0.15 * q[0, 0])
    pics = [min(A[(ray > a) & (ray < b)].max(initial=0), 1.2) for a, b in ((0.6, 1.5), (1.5, 2.4))]  # à 1 mm par pixel, un anneau peut être vide
    s = np.array([*H.ravel(), *rad, *pics, np.log(relief / max(bruit, 1e-7)), np.linalg.svd(J, compute_uv=False)[0]])
    return s if np.isfinite(s).all() else vide


def _bloc(t):
    return np.stack([signature(*(x[k] for x in t)) for k in range(len(t[0]))])


def lisible(S):
    return np.isfinite(S).all(1) & (S[:, -1] <= PIXEL * 2) & (np.nan_to_num(S[:, -2], nan=-9) >= np.log(RELIEF))


class Metrique:
    """cote = biais - |W (x - y)|², entre moyennes de fenêtres."""

    def __init__(self, W, biais, centre, echelle):
        self.W, self.biais, self.centre, self.echelle = W, float(biais), centre, echelle

    @classmethod
    def lire(cls, f):
        with np.load(f) as z:
            return cls(z["W"], z["biais"], z["centre"], z["echelle"])

    def z(self, x):
        return np.clip((x - self.centre) / self.echelle, -5, 5) @ self.W

    def cotes(self, x):
        z = self.z(x)
        return self.biais - ((z[:, None] - z[None]) ** 2).sum(-1)


# ------------------------------------------------------------------------------------------------ l'échelle et le zéro, sur des tissus mesurés


def photographies(a):
    """Signatures [matières, paquets, 16 fenêtres, 22] de matières mesurées, photographiées comme sur nos objets."""
    import torch

    from labo import lecteur as R

    R.N = 24
    f = torch.load(a.fonds, weights_only=False)
    g = torch.Generator().manual_seed(a.graine)
    sim = {f"sim{i}": x["sorte"] for i, x in enumerate(f["fiches"])}
    garde = [i for i, n in enumerate(f["noms"]) if sim.get(n, "tissu") in ("tissu", "tissu_duveteux", "daim", "satin", "cuir_graine")]
    X = np.full((len(garde), a.paquets, 16, len(NOMS) + 2), np.nan, np.float32)
    with ProcessPoolExecutor(a.fils) as ex, torch.no_grad():
        for p in range(a.paquets):
            T = []
            for d in range(0, len(garde), 20):
                i = torch.tensor(garde[d:d + 20])
                v, l, bon = R.dispositif(len(i), "cpu", g)
                v[:, 2] = v[:, 2].clamp_min(0.6)
                v = torch.nn.functional.normalize(v, dim=1)
                rep = lambda x: x.repeat_interleave(16, 0)
                t = R.lire_cartes(f["cartes"], rep(i), "cpu", g)
                rho = torch.exp(np.log(0.04) + np.log(0.7 / 0.04) * torch.rand(len(i), generator=g))
                I = R.photographier(R.eclairer(t, rep(v), rep(l), rep(rho)), rep(v), "cpu", g).numpy()
                T.append((I, np.broadcast_to(rep(bon).numpy()[:, :, None, None], I.shape), np.ones((len(I), 24, 24), bool), rep(l).numpy(), rep(v).numpy(), np.tile(np.eye(2) * R.MM, (len(I), 1, 1))))
            X[:, p] = np.concatenate(list(ex.map(_bloc, T))).reshape(len(garde), 16, -1)
            print(f"paquet {p + 1} sur {a.paquets}", flush=True)
    return X, [f["noms"][i] for i in garde], f["controle"][garde].numpy(), f["douteux"][garde][:, garde].numpy()


def apprendre(a):
    import torch
    from scipy.stats import rankdata

    cache = a.sortie.with_suffix(".fenetres.npz")
    if cache.exists():
        with np.load(cache) as z:
            X, noms, controle, douteux = z["X"], z["noms"], z["controle"], z["douteux"]
    else:
        X, noms, controle, douteux = photographies(a)
        np.savez(cache, X=X, noms=noms, controle=controle, douteux=douteux)
    ok = np.isfinite(X).all(-1) & (X[..., -2] >= np.log(RELIEF))
    x = np.where(ok[..., None], X, 0)[..., :-2]
    n = ok.sum(2)
    m = x.sum(2) / np.maximum(n, 1)[..., None]  # moyenne d'un paquet, comme d'une pièce
    lu = n >= 4
    centre, echelle = m[lu].mean(0), m[lu].std(0) + 1e-6
    Z, L, J = (torch.as_tensor(np.asarray(v)) for v in (np.clip((m - centre) / echelle, -5, 5), lu, douteux))
    numero = torch.arange(len(noms))[:, None].expand(len(noms), X.shape[1])

    def couples(sel):
        z, k = Z[sel][L[sel]].float(), numero[sel][L[sel]]
        i, j = torch.triu_indices(len(z), len(z), 1)
        garde = ~J[k[i], k[j]] | (k[i] == k[j])
        return z, i[garde], j[garde], k[i[garde]] == k[j[garde]]

    def perte(W, b, c):
        z, i, j, meme = c
        d = (z @ W).to(z)
        s = b - ((d[i] - d[j]) ** 2).sum(-1)
        return 0.5 * torch.nn.functional.softplus(-s[meme]).mean() + 0.5 * torch.nn.functional.softplus(s[~meme]).mean(), s, meme

    app, con = couples(torch.as_tensor(~controle)), couples(torch.as_tensor(controle))
    aire = lambda s, e: (lambda r: float((r[e].sum() - e.sum() * (e.sum() + 1) / 2) / (e.sum() * (~e).sum())))(rankdata(s))
    torch.manual_seed(0)
    W = (0.3 * torch.eye(len(NOMS), a.rang) + 0.02 * torch.randn(len(NOMS), a.rang)).requires_grad_(True)
    b = torch.tensor(1.0, requires_grad=True)
    opt = torch.optim.LBFGS([W, b], max_iter=300, line_search_fn="strong_wolfe")

    def tour():
        opt.zero_grad()
        l = perte(W, b, app)[0] + a.retrait * (W**2).sum()
        l.backward()
        return l

    opt.step(tour)
    with torch.no_grad():
        for nom, c in (("appris", app), ("contrôle", con)):
            l, s, e = perte(W, b, c)
            print(f"{nom} : {len(c[0])} paquets, perte {float(l):.3f}, aire {aire(s.numpy(), e.numpy()):.3f}, même {float(s[e].mean()):+.2f}, autre {float(s[~e].mean()):+.2f}, sous zéro {float((s[e] < 0).float().mean()):.0%} et {float((s[~e] < 0).float().mean()):.0%}", flush=True)
    np.savez(a.sortie, W=W.detach().numpy(), biais=float(b), centre=centre, echelle=echelle, noms=np.array(NOMS))


# ------------------------------------------------------------------------------------------------ les pièces d'un objet


def decrire(a):
    from labo.fenetres import Pieces

    a.sortie.mkdir(parents=True, exist_ok=True)
    for o in a.objets:
        p = Pieces(a.fenetres / f"{o}.npz")
        with ProcessPoolExecutor(a.fils) as ex:
            S = np.concatenate(list(ex.map(_bloc, p.blocs(200))))
        ok = lisible(S)
        w = p.v[:, 2] ** 2 * ok
        s = np.bincount(p.m, w, p.combien)
        x = np.stack([np.bincount(p.m, w * np.nan_to_num(v), p.combien) for v in S.T[:-2]], 1) / np.maximum(s, 1e-9)[:, None]
        n, total = np.bincount(p.m[ok], minlength=p.combien), np.bincount(p.m, minlength=p.combien)
        np.savez(a.sortie / f"{o}.npz", x=x, lues=n, vues=total, pieces=p.pieces, fenetres=S.astype(np.float32), m=p.m)
        print(f"{o:18s} {ok.mean():.0%} de fenêtres lisibles, {int((n >= 8).sum())} pièces sur {p.combien} avec avis", flush=True)


def cote_des_pieces(fichier, metrique):
    """Cote entre pièces, sa sûreté entre 0 et 1, et l'empreinte du découpage, comme `labo.trame.cote_des_pieces`."""
    with np.load(fichier) as z:
        x, lues, vues, nom = z["x"], z["lues"], z["vues"], str(z["pieces"])
    s = np.minimum(1, lues / SURES) * (lues >= 4) * np.minimum(1, 2 * lues / np.maximum(vues, 1))
    return metrique.cotes(x), np.sqrt(s[:, None] * s[None]), nom


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    b = s.add_parser("apprendre")
    b.add_argument("sortie", type=Path)
    b.add_argument("--fonds", type=Path, required=True)
    b.add_argument("--paquets", type=int, default=6, help="prises de vue par matière, seize fenêtres chacune")
    b.add_argument("--rang", type=int, default=12)
    b.add_argument("--retrait", type=float, default=1e-3)
    b.add_argument("--graine", type=int, default=1)
    b.add_argument("--fils", type=int, default=8)
    b.set_defaults(faire=apprendre)
    b = s.add_parser("decrire")
    b.add_argument("fenetres", type=Path)
    b.add_argument("sortie", type=Path)
    b.add_argument("--objets", type=lambda x: x.split(","), required=True)
    b.add_argument("--fils", type=int, default=6)
    b.set_defaults(faire=decrire)
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()
