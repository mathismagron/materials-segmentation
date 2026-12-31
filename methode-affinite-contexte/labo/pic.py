"""E201 : la couleur du miroir. Là où une lampe se voit franchement dans la surface, sa couleur est multipliée par celle de la matière : blanc pour un plastique, un vernis ou l'acier, orangé pour le cuivre.

    python -m labo.pic lire <pièces de labo.pieces3d> <sortie> --rasters <labo.refs> --lot jeu:tier:poses:objet [--fils 3]     # entre les pièces d'une carte, sans vérité : un veto pour `labo.reunir --pic <sortie>`

Une moyenne par cellule des excès de lumière ne lit pas cette couleur : le diffus et le reflet des objets voisins s'y mêlent (la teinte d'un même métal y varie de 0,15, autant que deux métaux). Ici, un couple (pixel, lampe) ne compte que si
sa lumière dépasse vingt fois la médiane du pixel sous toutes ses lampes, si la lampe est à peu près au miroir d'après le maillage, et s'il n'est pas saturé : un pixel saturé a la couleur du capteur.

Une lumière qui rebondit deux fois dans le même métal prend deux fois sa couleur : en logarithme, elle glisse le long d'une demi-droite partie du blanc, d'une à deux fois la valeur simple. Deux groupes de pièces sont donc deux matières si
leurs teintes sont éloignées ET si l'une n'est pas le rebond de l'autre. Seules parlent les pièces très brillantes : métaux, mais aussi émaux et vernis. Sur une peinture mate, la couleur diffuse finit par entrer dans le pic. Le veto se recalcule à chaque réunion, entre groupes : une seule pièce peut refléter un voisin coloré, un groupe entier non.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

FOIS, MINI, SATURE = 20.0, 0.01, 0.9  # un pic : tant de fois la médiane du pixel, cette clarté au moins, sous cette valeur brute
MIROIR = 25.0                         # degrés au plus entre la normale du maillage et le demi-vecteur. Large : un métal martelé s'écarte de son maillage. Quand les lampes entourent l'objet, un point mat éclairé par une seule dépasse aussi vingt fois sa médiane
CARREAU, PIXELS = 12, 6               # les pics se réunissent par carreaux de pixels, qui en ont au moins tant
CARREAUX, POSES, PIECES = 5, 2, 2     # une pièce est lue à partir de tant de carreaux sous tant de poses, un groupe parle à partir de tant de pièces lues
METAL = 1.8                           # force du reflet à partir de laquelle une pièce est dite métallique, la même que dans `labo.sombre`
ECART, HORS_DROITE, REBOND, SURS = 0.25, 0.10, 2.2, 3.0  # écart de teinte qui sépare, écart à la droite des rebonds, plus fort rapport d'un rebond à l'autre, dispersions à dépasser


def pics(I, ecartes):
    """`I` [lampes, h, w, 3] linéaire, `ecartes` [lampes, h, w] : pixels saturés ou loin du miroir. Rend l'excès de lumière au pic, réuni sur les lampes [h, w, 3], et où il y en a un [h, w]."""
    med = np.median(I, 0)
    fort = (I.mean(3) > np.maximum(FOIS * med.mean(2), MINI)) & ~ecartes
    return ((I - med) * fort[..., None]).sum(0), fort.any(0)


def loin_du_miroir(P, N, C, L):
    """[lampes, points] : la lampe est à plus de `MIROIR` degrés de se refléter vers la caméra, d'après le maillage. `P`, `N` [n, 3], `C` [3], `L` [lampes, 3]. Un point sans normale est loin de tout."""
    dire = lambda v: v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)
    H = dire(dire(C - P)[None] + dire(L[:, None] - P[None]))
    return (H * N[None]).sum(-1) < np.cos(np.radians(MIROIR))


def carreaux(E, vu, piece, pose):
    """[(pièce, pose, log R/V, log B/V)] : une teinte par carreau et par pièce. `piece` [h, w], -1 dehors."""
    y, x = np.nonzero(vu & (piece >= 0))
    if not len(y):
        return []
    cle = piece[y, x].astype(np.int64) * 10**8 + (y // CARREAU) * 10**4 + x // CARREAU
    u, i, n = np.unique(cle, return_inverse=True, return_counts=True)
    t = np.stack([np.bincount(i, E[y, x, c]) for c in range(3)], 1)
    ok = (n >= PIXELS) & (t.min(1) > 0)
    return [(int(k // 10**8), pose, *np.log(v[[0, 2]] / v[1])) for k, v in zip(u[ok], t[ok])]


def teintes_des_pieces(L, combien):
    """Teinte de chaque pièce [combien, 2], NaN pour celles que trop peu de pics montrent. `L` : les carreaux."""
    T, L = np.full((combien, 2), np.nan), np.asarray(L, float).reshape(-1, 4)
    for k in np.unique(L[:, 0]).astype(int):
        x = L[L[:, 0] == k]
        if len(x) >= CARREAUX and len(np.unique(x[:, 1])) >= POSES:
            T[k] = np.median(x[:, 2:], 0)
    return T


def resume(T):
    """(teinte, dispersion) d'un groupe, ou rien s'il a trop peu de pièces lues. `T` [pièces, 2]."""
    T = T[np.isfinite(T[:, 0])]
    if len(T) < PIECES:
        return None
    m = np.median(T, 0)
    return m, 1.48 * np.median(np.abs(T - m), 0)


def deux_matieres(a, b):
    """Deux teintes de groupe (`resume`) que ni la dispersion ni un rebond n'expliquent."""
    if a is None or b is None:
        return False
    (x, sx), (y, sy) = a, b
    if np.hypot(*(x - y)) <= max(ECART, SURS * np.sqrt((sx**2 + sy**2).sum())):
        return False
    court, long = (x, y) if x @ x <= y @ y else (y, x)
    k = court @ long / max(court @ court, 1e-9)
    return not (1 <= k <= REBOND and np.hypot(*(long - k * court)) <= HORS_DROITE)


def lire(a):
    import torch

    from affinite_contexte.calibration import echelle_rvb
    from affinite_contexte.garde import GARDE_VERITE
    from affinite_contexte.lecture import charger_scene
    from labo.trame import empreinte
    from labo.visuel import permettre

    jeu, tier, poses, objet = a.lot.split(":")
    permettre(objet, a.preuve_finale)
    d, ech = a.pieces / objet / "3d", np.asarray(echelle_rvb(), np.float32)
    with np.load(d / f"{objet}_surface.npz") as z:
        l = z["matiere"].astype(np.int64)
    with GARDE_VERITE:
        scene = charger_scene(jeu, objet, tier)

        def une(p):
            with np.load(d / f"{objet}_{tier}_p{p:02d}_v8.npz") as z:
                (h, w, q), (y0, x0) = (int(v) for v in z["forme"]), (int(v) for v in z["origine"])
                g, c = np.full(h * w, -1, np.int64), z["cellules"].astype(np.int64)
                g[c] = z["e"].astype(np.int64)
            r = torch.load(a.rasters / f"{objet}_{tier}_p{p:02d}_v8__0.pt", weights_only=False)
            assert np.array_equal(np.sort(c), np.asarray(r["place"]["cellules"])), f"{objet} pose {p} : pièces et mesures n'ont pas le même cadre"
            I, brut = scene.pile(p, (y0, y0 + h * q, x0, x0 + w * q))
            loin = np.ones((len(I), h * w), bool)
            loin[:, np.sort(c)] = loin_du_miroir(r["P"].double().numpy(), r["N"].double().numpy(), scene.C[p], np.asarray(scene.leds_monde(p)[0], float))
            plein = lambda x: x.reshape(*x.shape[:-1], h, w).repeat(q, -2).repeat(q, -1)[..., : I.shape[1], : I.shape[2]]
            bonnes = ~np.asarray(scene.exclues[p]) if getattr(scene, "exclues", None) is not None else np.ones(len(I), bool)
            sature = brut > SATURE if getattr(scene, "plafond", None) is None else (I >= SATURE * scene.plafond[:, None, None]).any(-1)
            return carreaux(*pics(I[bonnes] / ech, (sature | plein(loin))[bonnes]), plein(g), p)

        with ThreadPoolExecutor(a.fils) as ex:
            L = [x for r in ex.map(une, [int(p) for p in poses.split(",")]) for x in r]
    assert GARDE_VERITE.verite_open_count == 0
    T = teintes_des_pieces(L, int(l.max()) + 1)
    a.sortie.mkdir(parents=True, exist_ok=True)
    np.savez(a.sortie / f"{objet}.npz", teintes=T, carreaux=np.asarray(L, float).reshape(-1, 4), pieces=empreinte(l))
    print(f"{objet:16s} {int(np.isfinite(T[:, 0]).sum()):3d} pièces lues sur {len(T)}, {len(L)} carreaux", flush=True)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("commande", choices=("lire",))
    p.add_argument("pieces", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--lot", required=True)
    p.add_argument("--rasters", type=Path, required=True, help="mesures de `labo.refs` des mêmes vues : la place et la normale de chaque cellule")
    p.add_argument("--fils", type=int, default=3)
    p.add_argument("--preuve_finale", action="store_true")
    lire(p.parse_args(argv))


if __name__ == "__main__":
    principal()
