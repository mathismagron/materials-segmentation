"""E122 : juger la frontière entre deux régions qui se touchent, sans la couleur, face à de fausses frontières tracées à l'intérieur de chacune.

    python -m labo.reel.frontiere mesurer <dossier de regler_regions preparer> <sortie> --reglages <empiler.json> --essai "t13+M1+cinq" [--objets a,b]
    python -m labo.reel.frontiere juger <sortie>

De part et d'autre d'un bord, la normale, la distance et les lampes sont presque les mêmes. Le saut des mesures y dit donc surtout la matière. Un décor ne change que la couleur, une autre matière change aussi la
trame, le relief ou le reflet. Le repère vient de l'objet lui-même : le saut entre deux bandes voisines d'une même région, à la même distance.

Entrées : nos mesures physiques sans la couleur ni la forme. Aucune étiquette n'entre dans le calcul du saut, seulement dans `juger`.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
from scipy import ndimage
from scipy.spatial import cKDTree

from labo.reel.empiler import lecture_de
from labo.visuel import aire

SAUTE, LARGEUR = 2, 5      # cellules laissées de chaque côté du bord, puis largeur d'une bande
MINI = 25                  # cellules par bande dans une vue
NORMALES = 0.85


def mesures(d):
    """Mesures d'une vue sans couleur ni forme [Nc, C]."""
    from affinite_contexte.descripteurs import N_CANAUX
    from labo.posterieur import COULEUR, FORME

    x = d["x"].float()
    x = torch.cat([x, d["plus"].float()]) if "plus" in d else x
    garde = [c for c in range(x.shape[0]) if c not in {*COULEUR, *FORME}]
    x = torch.nan_to_num(x[garde]).numpy().T
    assert x.shape[1] > 60 and N_CANAUX <= d["x"].shape[0]
    return x


def bandes(carte, a, b, proche):
    """Masques des quatre bandes (loin dans A, près dans A, près dans B, loin dans B) autour du bord commun. `proche` : cellules qui touchent vraiment l'autre région sur la surface."""
    A, B = carte == a, carte == b
    bord_a, bord_b = A & proche & ndimage.binary_dilation(B), B & proche & ndimage.binary_dilation(A)
    if bord_a.sum() < 8 or bord_b.sum() < 8:
        return None
    da, db = ndimage.distance_transform_edt(~bord_b), ndimage.distance_transform_edt(~bord_a)  # distance au premier pixel de l'autre
    s, l = SAUTE, LARGEUR
    r = [A & (da > s + l) & (da <= s + 2 * l), A & (da > s) & (da <= s + l), B & (db > s) & (db <= s + l), B & (db > s + l) & (db <= s + 2 * l)]
    return r if min(x.sum() for x in r[1:3]) >= MINI else None


def un_objet(tache):
    from labo.reel.regler_regions import couples, regions_de

    f, r, essai, sortie = tache
    torch.set_num_threads(2)
    d = torch.load(f, weights_only=False)
    objet, membres = f.stem, essai.split("+")
    reg, R, n, base = regions_de(d, membres, r)
    _, _, _, matiere = couples(d, reg, R, n)
    arbre = cKDTree(np.c_[d["P"], 3 * d["pas"] * d["N"]])
    refs = Path.home() / "s/e102/refs"
    vrais, faux = {}, []
    for g in sorted((lecture_de(objet, membres[0]) / "lectures").glob(f"{objet}_*_v8.pt")):
        v = torch.load(refs / f"{g.stem}__0.pt", weights_only=False)
        h, w, _ = (int(x) for x in v["place"]["forme"])
        cel = np.sort(np.asarray(v["place"]["cellules"], np.int64))
        P, N = v["P"].float().numpy(), v["N"].float().numpy()
        e = reg[arbre.query(np.c_[P, 3 * d["pas"] * N])[1]]
        carte = np.full(h * w, -1)
        carte[cel] = e
        carte = carte.reshape(h, w)
        carte = np.where(carte >= 0, ndimage.median_filter(carte, 3), -1)
        rang = np.full(h * w, -1)
        rang[cel] = np.arange(len(cel))
        rang = rang.reshape(h, w)
        # deux cellules voisines dans l'image se touchent aussi sur la surface
        G = np.full((h, w, 3), np.nan, np.float32)
        G[rang >= 0] = P
        M = np.zeros((h, w, 3), np.float32)
        M[rang >= 0] = N
        pas = np.nanmedian(np.linalg.norm(G[:, 1:] - G[:, :-1], axis=-1))
        lien = np.zeros((h, w), bool)
        for ax in (0, 1):
            a_, b_ = [slice(None)] * 2, [slice(None)] * 2
            a_[ax], b_[ax] = slice(1, None), slice(None, -1)
            a_, b_ = tuple(a_), tuple(b_)
            ok = (np.linalg.norm(G[a_] - G[b_], axis=-1) < 3 * pas) & ((M[a_] * M[b_]).sum(-1) > NORMALES) & (carte[a_] != carte[b_]) & (carte[a_] >= 0) & (carte[b_] >= 0)
            lien[a_] |= ok
            lien[b_] |= ok
        X = mesures(v)
        paires = set()
        for ax in (0, 1):
            x, y = (carte[1:], carte[:-1]) if ax == 0 else (carte[:, 1:], carte[:, :-1])
            l = lien[1:] & lien[:-1] if ax == 0 else lien[:, 1:] & lien[:, :-1]
            i = l & (x != y) & (x >= 0) & (y >= 0)
            paires |= set(map(tuple, np.unique(np.sort(np.stack([x[i], y[i]], 1), 1), axis=0)))
        for a, b in paires:
            q = bandes(carte, a, b, lien)
            if q is None:
                continue
            m = [X[rang[z]].mean(0) if z.sum() >= MINI else None for z in q]
            poids = float(min(q[1].sum(), q[2].sum()))
            vrais.setdefault((int(a), int(b)), []).append((poids, m[1] - m[2]))
            faux += [(poids, m[i] - m[j]) for i, j in ((0, 1), (3, 2)) if m[i] is not None]
    if not faux or not vrais:
        return objet, None
    W, F = np.array([p for p, _ in faux]), np.stack([x for _, x in faux])
    S = (F * W[:, None]).T @ F / W.sum()  # ce que deux bandes d'une même région diffèrent, sur tout l'objet
    S = 0.8 * S + 0.2 * np.eye(len(S)) * np.trace(S) / len(S)
    w_, V_ = np.linalg.eigh(S)
    B = V_ / np.sqrt(np.maximum(w_, 1e-9))
    repere = float(np.average(((F @ B) ** 2).mean(1), weights=W))
    L = []
    for (a, b), l in vrais.items():
        p = np.array([x[0] for x in l])
        saut = np.average(np.stack([x[1] for x in l]), axis=0, weights=p) @ B  # les vues s'accordent sur un vrai saut, pas sur le bruit
        L.append({"a": a, "b": b, "saut": float(np.log(max((saut**2).mean(), 1e-9) / repere)), "vues": len(l), "cellules": float(p.sum()), "cote": float(base[a, b]),
                  "meme": None if not (matiere[a] and matiere[b]) else bool(matiere[a] == matiere[b]), "noms": [d["noms"][matiere[a]], d["noms"][matiere[b]]], "aire": float(n[a] * n[b])})
    (sortie / f"{objet}.json").write_text(json.dumps(L, ensure_ascii=False), encoding="utf-8")
    return objet, len(L)


def juger(a):
    """Aire « même ou autre » sur les couples qui se touchent : saut au bord, cote de la chaîne, et les deux réunis par une règle apprise sur les autres objets."""
    from labo.reel.regle import ajuster, appliquer

    O = {f.stem: [x for x in json.loads(f.read_text(encoding="utf-8")) if x["meme"] is not None] for f in sorted(a.sortie.glob("*.json"))}
    A = lambda s, y: aire(np.array(s)[y], np.array(s)[~y]) if y.any() and (~y).any() else float("nan")
    B = {}
    for o, L in O.items():
        if not L:
            continue
        y = np.array([x["meme"] for x in L])
        w = np.sqrt([x["cellules"] for x in L])
        w = np.where(y, w / max(w[y].sum(), 1e-9), w / max(w[~y].sum(), 1e-9))
        B[o] = (torch.tensor([[-x["saut"], x["cote"]] for x in L], dtype=torch.double), torch.tensor(y, dtype=torch.double), torch.tensor(w / w.sum(), dtype=torch.double), y, L)
    ecole = [o for o in B if o not in ("minotaur", "plate", "sneakers")]
    print(f"{'objet':16s} {'couples':>8s} {'aire saut':>10s} {'aire cote':>10s} {'aire deux':>10s}   perte cote, perte deux")
    T = []
    for o, (X, y_, w, y, L) in B.items():
        autres = [B[x][:3] for x in ecole if x != o]
        p1, p2 = ajuster("somme", [(x[:, 1:], q, z) for x, q, z in autres], 1), ajuster("somme", autres, 2)
        s2 = appliquer("somme", p2, X).numpy()
        ce = lambda p, x: float((w * torch.nn.functional.binary_cross_entropy_with_logits(appliquer("somme", p, x), y_, reduction="none")).sum())
        l = (A([x["saut"] for x in L], y), A([-x["cote"] for x in L], y), A(-s2, y), ce(p1, X[:, 1:]), ce(p2, X))
        T.append((o, *l))
        print(f"{o:16s} {int(y.sum()):3d}+{int((~y).sum()):<4d} {l[0]:10.3f} {l[1]:10.3f} {l[2]:10.3f}   {l[3]:.3f} {l[4]:.3f}")
    m = lambda i, g: np.nanmean([t[i] for t in T if t[0] in g])
    print(f"{'moyenne réglage':16s} {'':8s} {m(1, ecole):10.3f} {m(2, ecole):10.3f} {m(3, ecole):10.3f}   {m(4, ecole):.3f} {m(5, ecole):.3f}   poids appris (saut, cote) {[round(float(x) ** 2, 2) for x in p2[0]]}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    b = s.add_parser("mesurer")
    b.add_argument("dossier", type=Path)
    b.add_argument("sortie", type=Path)
    b.add_argument("--reglages", type=Path, required=True)
    b.add_argument("--essai", required=True)
    b.add_argument("--objets")
    b.add_argument("--fils", type=int, default=5)
    c = s.add_parser("juger")
    c.add_argument("sortie", type=Path)
    a = p.parse_args()
    if a.commande == "juger":
        juger(a)
    else:
        a.sortie.mkdir(parents=True, exist_ok=True)
        r = json.loads(a.reglages.read_text(encoding="utf-8"))[a.essai]
        fs = [f for f in sorted(a.dossier.glob("*.pt")) if not a.objets or f.stem in a.objets.split(",")]
        with ProcessPoolExecutor(a.fils) as ex:
            for o, k in ex.map(un_objet, [(f, r, a.essai, a.sortie) for f in fs]):
                print(o, k, "couples qui se touchent", flush=True)
