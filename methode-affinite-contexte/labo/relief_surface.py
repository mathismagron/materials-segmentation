"""E157 : le relief posé sur la surface, réuni depuis toutes les poses, au lieu d'être lu vue par vue.

    python -m labo.relief_surface decrire <pièces de labo.pieces3d decouper> <sortie> --rasters <dossier> --tetes <tete.pt> [...]
    python -m labo.relief_surface comparer <pièces> <description> [<description> ...] --rasters <dossier>

Le relief au pixel d'un même endroit se répète d'une pose à l'autre (corrélation de 0,5 à 0,85 sur `sneakers`), alors que le bruit change. `labo.trame` décrit chaque fenêtre d'une seule vue, puis moyenne les descriptions :
le motif reste noyé dans chaque fenêtre. Ici, une fenêtre est ancrée sur la surface, chaque vue y dépose ses pentes dans le même repère tangent, et la moyenne se fait sur les pentes, avant toute description.

Chaque vue pèse par la netteté (cosinus sur taille du pixel) et par son bruit, lu dans ses pentes elles-mêmes : un vrai relief dérive d'une hauteur, donc ses pentes n'ont pas de rotationnel, le bruit si.
Le fichier rendu a la forme de celui de `labo.trame decrire` : `labo.reunir --trame` le lit sans rien changer.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from scipy.spatial import cKDTree

from labo.trame import FACE, MM, PURE, TAILLES, cadre, cote_des_pieces, empreinte, lire_tete, lisible, mesurer, nettoyer

ANCRES = 80      # fenêtres tirées par pièce
LOIN = 1.0       # mm au plus entre une ancre et la cellule qui la voit : au-delà, un autre morceau la cache
MEME_COTE = 0.9  # cosinus au moins entre la normale de l'ancre et celle de la cellule
AXE = 110        # canal du cosinus de l'inclinaison


def charger_vue(raster, piece=None):
    """Ce qu'une vue sait de la surface. `piece` : numéro de chaque cellule, -1 pour rien."""
    from labo.sim2.stockage import lire_lecture

    d = lire_lecture(raster)
    G, T, axe = cadre(d)
    y, x = (G >= 0).nonzero(as_tuple=True)
    P, pos = d["P"].float(), torch.full((len(d["P"]), 2), -1)
    pos[G[y, x]] = torch.stack([x, y], 1)
    vues = torch.zeros(len(P), dtype=torch.bool)
    vues[G[y, x]] = True
    L = None if piece is None else torch.where(G >= 0, torch.as_tensor(np.asarray(piece)).long()[G.clamp_min(0)], -1)
    ou = vues.nonzero()[:, 0]
    return {"G": G, "T": T, "axe": axe, "q": int(d["q"]), "P": P, "N": F.normalize(d["N"].float(), dim=1), "cos": d["x"][AXE].float(), "pos": pos, "L": L, "ou": ou, "arbre": cKDTree(P[ou].numpy())}


def reperes(N):
    """Repère tangent [m, 2, 3] de chaque ancre. Il ne dépend que de sa normale, donc pas de la vue."""
    a = torch.where((N[:, :1].abs() < 0.8), torch.tensor([[1.0, 0, 0]]), torch.tensor([[0, 1.0, 0]]))
    e = F.normalize(a - (a * N).sum(1, keepdim=True) * N, dim=1)
    return torch.stack([e, torch.linalg.cross(N, e)], 1)


def lire_ancres(v, P, N, E, n, pieces=None):
    """Pentes que la vue `v` donne autour des ancres, dans leur repère : (numéros des ancres vues, [k, 2, n, n], mm par pixel, cosinus, part de la fenêtre dans la pièce de l'ancre)."""
    k, q, G = 3, v["q"], v["G"]
    loin, c = v["arbre"].query(P.numpy())
    c = v["ou"][torch.as_tensor(c)]
    x, y = v["pos"][c].T
    dedans = (x >= k) & (y >= k) & (y < G.shape[0] - k) & (x < G.shape[1] - k)
    ok = dedans & torch.as_tensor(loin <= LOIN) & (v["cos"][c] > FACE) & ((v["N"][c] * N).sum(1) > MEME_COTE)
    W = torch.stack([G[y.clamp(0, G.shape[0] - 1), (x + s).clamp(0, G.shape[1] - 1)] for s in (k, -k)] + [G[(y + s).clamp(0, G.shape[0] - 1), x.clamp(0, G.shape[1] - 1)] for s in (k, -k)])
    ok &= (W >= 0).all(0)
    i = ok.nonzero()[:, 0]
    vide = (i[:0], torch.zeros(0, 2, n, n), torch.zeros(0), torch.zeros(0), torch.zeros(0))
    if not len(i):
        return vide
    c, x, y, W, e = c[i], x[i], y[i], W[:, i], E[i]
    J = e @ torch.stack([v["P"][W[0]] - v["P"][W[1]], v["P"][W[2]] - v["P"][W[3]]], -1) / (2 * k * q)  # mm du plan tangent par pixel
    bon = torch.linalg.det(J).abs() > 1e-4
    i, c, x, y, e, J = i[bon], c[bon], x[bon], y[bon], e[bon], J[bon]
    if not len(i):
        return vide
    s = (torch.arange(n) - (n - 1) / 2) * MM
    b, a = torch.meshgrid(s, s, indexing="ij")
    grille = torch.stack([a, b], -1).view(-1, 2)
    ecart = torch.einsum("mij,mj->mi", e, P[i] - v["P"][c])  # l'ancre n'est pas au centre de sa cellule
    p = torch.einsum("mij,mgj->mgi", torch.linalg.inv(J), grille + ecart[:, None]) + torch.stack([x, y], -1)[:, None] * q + (q - 1) / 2
    T = v["T"]
    H, L = T.shape[1:]
    t = F.grid_sample(T[None], ((2 * p + 1) / p.new_tensor([L, H]) - 1)[None], mode="bilinear", align_corners=False)[0]
    plein = t[2] > 0.5
    t = torch.where(plein, t[:2] / t[2].clamp_min(0.5), torch.nan)
    t = torch.where(plein, t, t.nanmean(-1, keepdim=True)).nan_to_num(0).transpose(0, 1)
    pure = plein.float().mean(1)
    if pieces is not None and v["L"] is not None:
        cc = (p / q).round().long()
        pure = ((v["L"][cc[..., 1].clamp(0, G.shape[0] - 1), cc[..., 0].clamp(0, G.shape[1] - 1)] == pieces[i, None]) & plein).float().mean(1)
    u = F.normalize(v["axe"] - (N[i] @ v["axe"])[:, None] * N[i], dim=1)  # les pentes suivent les lignes de la photo : on les tourne vers le repère de l'ancre
    R = torch.stack([torch.einsum("mij,mj->mi", e, u), torch.einsum("mij,mj->mi", e, torch.linalg.cross(N[i], u))], 2)
    return i, torch.einsum("mij,mjg->mig", R, t).view(-1, 2, n, n), torch.linalg.matrix_norm(J, 2), v["cos"][c], pure


def reunir_relief(vues, P, N, n, pieces=None):
    """Fenêtre de pentes de chaque ancre, moyenne pesée de ses vues : ([m, 2, n, n] nettoyée, vues [m], mm par pixel [m], pureté [m])."""
    m, E = len(P), reperes(N)
    somme, poids, combien, fin, pur = torch.zeros(m, 2, n, n), torch.zeros(m), torch.zeros(m), torch.full((m,), torch.inf), torch.zeros(m)
    for v in vues:
        i, t, mm, cos, pure = lire_ancres(v, P, N, E, n, pieces)
        i, t, mm, cos, pure = (x[pure > PURE] for x in (i, t, mm, cos, pure)) if len(i) else (i, t, mm, cos, pure)
        if not len(i):
            continue
        t = nettoyer(t)
        f, r = mesurer(t)
        bruit = 2 * f**2 / (1 + r)  # énergie du rotationnel : du bruit seul
        w = (cos / mm) ** 2 / (bruit + 1e-4)
        somme.index_add_(0, i, t * w[:, None, None, None]), poids.index_add_(0, i, w), combien.index_add_(0, i, torch.ones(len(i))), pur.index_add_(0, i, pure * w)
        fin[i] = torch.minimum(fin[i], mm)
    return somme / poids.clamp_min(1e-9)[:, None, None, None], combien, fin, pur / poids.clamp_min(1e-9)


def ancres(l, combien=ANCRES, graine=0):
    """`combien` noeuds de la surface tirés dans chaque pièce."""
    h, L = np.random.default_rng(graine), []
    ordre = np.argsort(l, kind="stable")
    for k in np.split(ordre, np.flatnonzero(np.diff(l[ordre])) + 1):
        L.append(h.choice(k, min(combien, len(k)), False))
    return torch.as_tensor(np.sort(np.concatenate(L)))


def vues_du(objet, pieces, rasters):
    V = []
    for f in sorted((pieces / objet / "3d").glob(f"{objet}_*_v8.npz")):
        with np.load(f) as z:
            e = z["e"].astype(np.int64)[np.argsort(z["cellules"])]
        V.append(charger_vue(rasters / f"{f.stem}__0.pt", e))
    return V


@torch.no_grad()
def decrire_un(objet, a):
    torch.set_num_threads(a.coeurs)
    T = [lire_tete(f) for f in a.tetes]
    with np.load(a.pieces / objet / "3d" / f"{objet}_surface.npz") as z:
        P, N, l = torch.from_numpy(z["points"]).float(), torch.from_numpy(z["normales"]).float(), z["matiere"].astype(np.int64)
    K, V, i = int(l.max()) + 1, vues_du(objet, a.pieces, a.rasters), ancres(l, a.ancres)
    i = i[N[i].norm(dim=1) > 0.5]
    k = torch.as_tensor(l)[i]
    Z, lues, pures = torch.zeros(K, len(TAILLES), len(T), T[0].tete[-1].out_features), torch.zeros(K, len(TAILLES)), torch.zeros(K, len(TAILLES))
    vues = torch.zeros(K, len(TAILLES))
    for j, n in enumerate(TAILLES):
        t, combien, mm, _ = reunir_relief(V, P[i], F.normalize(N[i], dim=1), n, k)
        ok = combien > 0
        vu = torch.zeros_like(ok)
        vu[ok] = lisible(t[ok], mm[ok])
        pures[:, j].index_add_(0, k[ok], torch.ones(int(ok.sum()))), lues[:, j].index_add_(0, k[vu], torch.ones(int(vu.sum()))), vues[:, j].index_add_(0, k[ok], combien[ok])
        for b in vu.nonzero()[:, 0].split(2000):
            Z[:, j].index_add_(0, k[b], torch.stack([m(t[b]) for m in T], 1))
    a.sortie.mkdir(parents=True, exist_ok=True)
    np.savez(a.sortie / f"{objet}.npz", z=(Z / lues.clamp_min(1)[..., None, None]).numpy(), lues=lues.numpy(), pures=pures.numpy(), biais=torch.stack([m.biais for m in T], 1).numpy(), pieces=empreinte(l), vues=(vues / pures.clamp_min(1)).numpy())
    return objet, K, lues.numpy(), pures.numpy()


def decrire(a):
    assert "straw_hat" not in a.objets, "straw_hat ne se lit pas ici"
    with ProcessPoolExecutor(min(a.fils, len(a.objets))) as ex:
        for o, K, lues, pures in ex.map(decrire_un, a.objets, [a] * len(a.objets)):
            print(f"{o:14s} {K:4d} pièces, avec avis : " + ", ".join(f"{int((lues[:, j] >= 10).sum())} à {n * MM:g} mm" for j, n in enumerate(TAILLES)) + f", ancres lisibles {lues.sum() / max(1, pures.sum()):.0%}", flush=True)


def matieres_des_pieces(objet, pieces, rasters):
    """Matière vraie la plus fréquente de chaque pièce et sa part, en cellules. `sneakers` : zone de réglage seule."""
    from labo.reel.cotes import verite_de
    from labo.reel.zones import cote

    C, noms = None, []
    for f in sorted((pieces / objet / "3d").glob(f"{objet}_*_v8.npz")):
        d = torch.load(rasters / f"{f.stem}__0.pt", weights_only=False)
        with np.load(f) as z:
            l = z["e"].astype(np.int64)[np.argsort(z["cellules"])]
        e, noms = verite_de(f.stem, d)
        e = np.maximum(e, 0)
        if objet == "sneakers":
            e = np.where(cote(d["P"].float().numpy()) == -1, e, 0)
        C = np.zeros((4000, 256)) if C is None else C
        np.add.at(C, (l, e), 1)
    n = C[:, 1:].sum(1)
    return np.where(n > 0, C[:, 1:].argmax(1) + 1, 0), C[:, 1:].max(1) / np.maximum(n, 1), n, noms


def comparer(a):
    """Pour chaque description : la trame sépare-t-elle les vraies matières ? Couples de pièces pures, tous deux lisibles : aire, part de couples jugés, cote de même matière et d'autre matière."""
    for o in a.objets:
        m, part, n, noms = matieres_des_pieces(o, a.pieces, a.rasters)
        for f in a.descriptions:
            S, sur, _ = cote_des_pieces(f / f"{o}.npz")
            K = len(S)
            bon = (m[:K] > 0) & (part[:K] > 0.9) & (n[:K] > 50)
            i, j = np.triu_indices(K, 1)
            g = bon[i] & bon[j]
            i, j = i[g], j[g]
            meme, s, w = m[i] == m[j], S[i, j], sur[i, j]
            v = w > 0.3
            x, y = s[v & meme], s[v & ~meme]
            aire = float((x[:, None] > y[None]).mean()) if len(x) and len(y) else float("nan")
            print(f"{o:14s} {f.name:22s} couples jugés {v.mean():5.1%}  aire {aire:.3f}  même {np.median(x) if len(x) else np.nan:+.2f} ({(x < -1).mean() if len(x) else np.nan:.0%} sous -1)  autre {np.median(y) if len(y) else np.nan:+.2f} ({(y < -1).mean() if len(y) else np.nan:.0%} sous -1)", flush=True)


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="action", required=True)
    maison = Path.home() / "s"
    q = s.add_parser("decrire")
    q.add_argument("pieces", type=Path), q.add_argument("sortie", type=Path)
    q.add_argument("--tetes", type=Path, nargs="+", required=True)
    q.add_argument("--ancres", type=int, default=ANCRES)
    q.add_argument("--coeurs", type=int, default=2)
    q.set_defaults(faire=decrire)
    r = s.add_parser("comparer")
    r.add_argument("pieces", type=Path), r.add_argument("descriptions", type=Path, nargs="+")
    r.set_defaults(faire=comparer)
    for x in (q, r):
        x.add_argument("--rasters", type=Path, default=maison / "e102/refs")
        x.add_argument("--objets", type=lambda t: t.split(","), default="sneakers,Shoe,Moulage,minotaur,buddha,moka_pot,plate".split(","))
        x.add_argument("--fils", type=int, default=3)
    a = p.parse_args()
    a.faire(a)


if __name__ == "__main__":
    principal()
