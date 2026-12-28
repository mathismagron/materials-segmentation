"""E069 : une seule partition de la surface, à partir de lectures faites depuis plusieurs vues de référence d'un même objet.

python -m labo.surface <lecture> <rasters> <sortie> [--objets a,b] [--decalage 0.5] [--avis dossier:poids[:zéro] ...]
`lecture` : dossier de `labo.gpu --garder`, un cas par pose. `rasters` : dossier de `labo.refs`, pour le point et la normale de chaque cellule.
Écrit `<sortie>/<cas>.npz` au format de `labo.gpu`, avec les mêmes numéros de matière dans toutes les poses, et `<sortie>/<objet>_surface.npz`
(points, normales, matière). Aucune vérité n'est lue.

La log-cote de deux points est la moyenne des vues qui voient les deux, pesée par l'inclinaison. Elle vient de la lecture entière seule : les tuiles
gravent leurs erreurs dans le consensus. Chaque pose garde ses propres régions, donc ses bords, sauf une région que la surface partage
entre deux matières : elle se découpe (`etiqueter`). `--pure 0` rend l'ancien vote par région entière.

`--avis` (E102) : second avis, `<dossier>/<cas>__0.npz` avec `tete` [Nc, d] et `biais` (`labo.tete_visuelle decrire`). Sa log-cote, bornée comme celle du réseau, s'ajoute avec son poids.
Le poids du réseau reste 1 : à poids nul on retrouve la carte d'avant."""

import argparse
from pathlib import Path

import numpy as np
import torch
from scipy.spatial import cKDTree

from affinite_contexte.fusion import completer
from affinite_contexte.partition import BORNE, appuis_min
from labo.pyramide import deux_matrices, melanger, par_niveau, reprendre

RASANT = 0.05


BORNE_AVIS = 6.0
PURE = 0.9  # part des appuis d'une région qui doivent s'accorder pour qu'elle garde une seule étiquette


def second_avis(dossier, cas, cellules, zero=0.0):
    """Log-cote entre cellules d'un avis appris ailleurs, bornée. `zero` : la cote qui, chez lui, ne penche d'aucun côté."""
    with np.load(Path(dossier) / f"{cas}__0.npz") as f:
        z, biais = torch.from_numpy(f["tete"].astype(np.float32))[cellules], float(f["biais"])
    return (biais - zero - torch.cdist(z, z) ** 2).clamp(-BORNE_AVIS, BORNE_AVIS)


def avis_lu(x):
    dossier, *nombres = x.split(":")
    return (dossier, *map(float, nombres))


def vue(lecture, raster, cas, avis=()):
    """Log-cotes entières entre appuis, points, normales, poids de vue, et de quoi étiqueter toutes les cellules."""
    la, ia, n = reprendre(lecture / "lectures" / f"{cas}.pt")
    d = torch.load(raster / f"{cas}__0.pt", weights_only=False)
    S = melanger(par_niveau(la, len(ia)), {"entier": 1})
    with np.load(lecture / f"{cas}.npz") as z:
        assert len(d["P"]) == n == len(z["regions"]), cas
        f = {k: z[k] for k in z.files}
    i = torch.as_tensor(ia)
    for dossier, poids, *zero in avis:
        S = (S + poids * second_avis(dossier, cas, i, *zero).to(S)).clamp(-BORNE, BORNE)  # la partition suppose des log-cotes bornées
    cos = d["x"][110].float()[i].clamp(RASANT, 1).numpy()  # inclinaison de la surface face à la caméra
    return {"S": (S + S.T) / 2, "P": d["P"].float()[i].numpy(), "N": d["N"].float()[i].numpy(), "F": cos**2, "n": n, "f": f, "ia": ia, "Pc": d["P"].float().numpy(), "Nc": d["N"].float().numpy()}


def nappe(V, cles=("S",), points=3000, graine=0, tau=0.0, valeurs=()):
    """Points tirés sur la surface, et pour chaque clé de `V` la log-cote entre ces points, réunie sur toutes les vues. Un point vu par m poses compte m fois moins dans chacune.

    `tau` (E116) : 0, la moyenne des vues. Plus il est grand, plus la vue la plus sévère l'emporte : -log(moyenne de exp(-tau S)) / tau. Un reflet ou une trame ne se voient que sous quelques angles.
    `valeurs` (E129) : clés de `V` qui portent un vecteur par appui. Chaque point reçoit la moyenne de ses vecteurs sur toutes les vues qui le voient, rendue sous la même clé.
    Rend P, N, le pas moyen entre appuis, la liste (vue, appui) des points, et {clé: S}."""
    h, K = np.random.default_rng(graine), len(V)
    arbres = [cKDTree(v["P"]) for v in V]
    pas = [np.median(a.query(v["P"], k=2)[0][:, 1]) for a, v in zip(arbres, V)]
    corr = [[None] * K for _ in V]
    for k in range(K):
        for j in range(K):
            d, i = arbres[j].query(V[k]["P"])
            corr[k][j] = np.where((d < 2.5 * pas[j]) & ((V[k]["N"] * V[j]["N"][i]).sum(1) > 0.7), i, -1)
    pool = []
    for k in range(K):
        m = sum(c >= 0 for c in corr[k])
        w = (V[k]["F"] > 1.05 * RASANT**2) / np.maximum(m, 1)
        pool += [(k, i) for i in h.choice(len(w), min(points // K, int((w > 0).sum())), replace=False, p=w / w.sum())]
    L = len(pool)
    num, den = {c: torch.zeros(L, L) for c in cles}, torch.zeros(L, L)
    val, vu = {c: torch.zeros(L, V[0][c].shape[1]) for c in valeurs}, torch.zeros(L)
    for j in range(K):
        idx = np.array([corr[k][j][i] for k, i in pool])
        vus = np.flatnonzero(idx >= 0)
        w = torch.as_tensor(V[j]["F"][idx[vus]], dtype=torch.float32)
        a, b = torch.as_tensor(vus), torch.as_tensor(idx[vus])
        for c in cles:
            x = V[j][c][b[:, None], b]
            num[c][a[:, None], a] += (torch.exp(-tau * x) if tau else x) * w[:, None] * w
        den[a[:, None], a] += w[:, None] * w
        vu[a] += w
        for c in valeurs:
            val[c][a] += w[:, None] * V[j][c][b]
    sortie = {c: x / vu.clamp_min(1e-9)[:, None] for c, x in val.items()}
    for c in cles:
        S = num[c] / den.clamp_min(1e-9)
        if tau:
            S = torch.where(den > 0, -torch.log(S.clamp_min(1e-12)) / tau, 0.0)
        S, _ = completer(S, den > 0)
        sortie[c] = (S + S.T) / 2
    P, N = (np.array([V[k][c][i] for k, i in pool]) for c in ("P", "N"))
    return P, N, np.mean(pas), pool, sortie


def partager(V, decalage, points=3000, graine=0, tau=0.0):
    """Points tirés sur la surface et leur matière."""
    P, N, pas, pool, s = nappe(V, points=points, graine=graine, tau=tau)
    r, (g,) = deux_matrices(s["S"], s["S"], appuis_min(len(pool), int(np.mean([v["n"] for v in V]))), [decalage])
    return P, N, g[r], pas


def etiqueter(v, sur, K, pas, pure=PURE):
    """Étiquette de chaque cellule d'une pose, d'après celle de ses appuis. Une région presque unanime la prend en bloc et garde ses bords nets.

    Une région mêlée se découpe : chaque cellule suit les appuis voisins sur la surface. Sinon une pose qui réunit marbre et patine imposerait son erreur à la carte commune (E102)."""
    reg, regions = v["f"]["reg_appuis"], v["f"]["regions"]
    s = np.zeros((int(max(regions.max(), reg.max())) + 1, K))
    np.add.at(s, (reg, sur), 1)
    t = s.argmax(1)[regions]
    melee = (s.max(1) < pure * s.sum(1))[regions]
    if melee.any():
        i = cKDTree(np.c_[v["P"], 3 * pas * v["N"]]).query(np.c_[v["Pc"][melee], 3 * pas * v["Nc"][melee]], k=min(5, len(sur)))[1]
        t[melee] = (sur[i][..., None] == np.arange(K)).sum(1).argmax(1)
    return t.astype(np.uint8)


def fins(v, sur, K, pas, nappe, e, S, avis, pure=PURE):
    """E128 : bords repris d'après les avis (`labo.bords`), appuis puis cellules. Une région du réseau presque unanime garde une seule étiquette, donc ses bords. `pure` au-delà de 1 : les cellules seules décident."""
    from labo.bords import affiner_appuis, affiner_cellules, possibles

    lieu = lambda P, N: possibles(nappe, e, np.c_[P, 3 * pas * N], K)
    sur = affiner_appuis(S, v["P"], v["N"], pas, sur, K, lieu(v["P"], v["N"]))
    t = affiner_cellules(v["P"], v["N"], v["Pc"], v["Nc"], v["ia"], pas, sur, K, avis, lieu(v["Pc"], v["Nc"]))
    regions = v["f"]["regions"].astype(np.int64)
    s = np.zeros((int(regions.max()) + 1, K))
    np.add.at(s, (regions, t), 1)
    return np.where((s.max(1) >= pure * s.sum(1))[regions], s.argmax(1)[regions], t).astype(np.uint8)


def ecrire(V, cas, objet, sortie, decalage, pure=PURE, tau=0.0, partage=None, bords=None):
    """La partition de la surface et une carte par pose, aux mêmes numéros. Rend le nombre de matières. `partage` : (P, N, matière, pas) décidés ailleurs (`labo.regions`). `bords` : pour chaque vue, sa log-cote entre appuis et ses avis par cellule (`fins`)."""
    P, N, e, pas = partage or partager(V, decalage, tau=tau)
    K = int(e.max()) + 1
    arbre = cKDTree(np.c_[P, 3 * pas * N])
    for i, (c, v) in enumerate(zip(cas, V)):
        sur = e[arbre.query(np.c_[v["P"], 3 * pas * v["N"]])[1]]
        t = fins(v, sur, K, pas, arbre, e, *bords[i], pure) if bords else etiqueter(v, sur, K, pas, pure)
        np.savez_compressed(sortie / f"{c}.npz", e=t, tous=t[None], decalages=np.array([decalage]), **{k: v["f"][k] for k in ("forme", "origine", "cellules") if k in v["f"]})
    np.savez_compressed(sortie / f"{objet}_surface.npz", points=P, normales=N, matiere=e.astype(np.uint8))
    return K


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("lecture", type=Path)
    p.add_argument("rasters", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--objets")
    p.add_argument("--decalage", type=float, default=0.5)
    p.add_argument("--pure", type=float, default=PURE)
    p.add_argument("--tau", type=float, default=0.0)
    p.add_argument("--avis", nargs="*", default=[], type=avis_lu)
    a = p.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    par = {}
    for f in sorted((a.lecture / "lectures").glob("*_p*_v8.pt")):
        par.setdefault(f.stem.rsplit("_", 2)[0], []).append(f.stem)
    for objet, cas in par.items():
        if len(cas) < 2 or a.objets and not any(objet.startswith(o) for o in a.objets.split(",")):
            continue
        V = [vue(a.lecture, a.rasters, c, a.avis) for c in cas]
        print(objet, len(cas), "poses", ecrire(V, cas, objet, a.sortie, a.decalage, a.pure, a.tau), "matières", flush=True)
