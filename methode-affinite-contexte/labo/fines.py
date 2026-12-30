"""E179 : les mesures fines comme avis entre pièces.

    python -m labo.fines decrire <pièces de labo.pieces3d decouper> <sortie> --objets a,b [--par 8] [--fils 4]

Pour chaque pièce, `labo.mesures_fines` (`residu` et `sens`) sur ses fenêtres pures dans toutes les vues, une fois par couleur de la photo : moyenne pesée par l'inclinaison, écart entre fenêtres, nombre de fenêtres.
`<sortie>/<objet>.npz` : `x` [K, 3, D], `s` [K, 3, D], `clarte` [K, 3] (log de l'albédo par couleur), `n` [K], `vues` [K], `pieces` (empreinte du découpage). Aucune vérité lue.

Pourquoi par couleur. Une surface renvoie albédo x ombrage + reflet, et le reflet ne dépend pas de l'albédo. Divisé par la clarté, le même reflet compte dix fois plus sur un tissu noir que sur le même tissu en jaune : la mesure lisait la couleur
(doublure noire et languette jaune de `sneakers`, une même maille, séparées à 1,00). Mais dans le bleu, ce jaune est presque aussi sombre que ce noir. Deux pièces se comparent donc dans les couleurs où leurs clartés se ressemblent le plus, et l'avis se tait
quand aucune ne s'accorde (`distance`).
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

_SCENE = {}


def scene(objet):
    """Une scène par processus : relire un maillage de 28 millions de faces à chaque vue coûterait plus que la mesure."""
    from affinite_contexte.lecture import charger_scene
    from labo.envers import scene_de
    from labo.reel.avis import MESURES

    if objet not in _SCENE:
        _SCENE.clear()
        _SCENE[objet] = charger_scene("bonn2012", objet, "d8") if objet in MESURES else scene_de(objet)
    return _SCENE[objet]


def sans_rebond(scene_, vues, points, normales, grille, h, w, *_, **k):
    """`affinite_contexte.extraction` calcule aussi la lumière renvoyée par l'objet, la moitié du temps. Rien ici ne la lit."""
    n = len(scene_.leds["I0"])
    return np.zeros(1, int), np.zeros(1), np.zeros((1, len(vues), n), np.float32), np.full((1, 1), -1, np.int32)


def une_vue(tache):
    from affinite_contexte import extraction
    from affinite_contexte.descripteurs import depuis_cache
    from labo import mesures_fines as M
    from labo.envers import de_dos
    from labo.fenetres import fenetres

    objet, fichier, par = tache
    torch.set_num_threads(1)
    extraction._indirect = sans_rebond
    pose = int(fichier.stem.rsplit("_p", 1)[1][:2])
    with np.load(fichier) as z:
        e, cellules, (h, w, q), origine = z["e"].astype(np.int64), z["cellules"], (int(v) for v in z["forme"]), z["origine"]
    s = scene(objet)
    c = extraction.extraire(s, pose, 1)
    assert [int(v) for v in c["forme"]] == [h, w, q] and (np.asarray(c["origine"]) == origine).all(), f"{fichier.stem} : cadre différent"
    lot = depuis_cache(c, None, "cpu")
    m = np.zeros(h * w, np.int64)
    m[cellules] = e + 1  # 0 : rien
    m = m.reshape(h, w).repeat(q, 0).repeat(q, 1)
    dos = de_dos(s, pose, lot.P.numpy(), (lot.Ng.abs().sum(1) > 0).numpy())  # l'intérieur vu par une ouverture n'est pas la pièce qui l'entoure dans l'image (E161)
    m[(lot.px // (w * q)).numpy()[dos], (lot.px % (w * q)).numpy()[dos]] = 0
    F = fenetres(lot, m, par, np.random.default_rng(pose), (0.6, 0.18), 1)  # une pièce est plus petite et plus tordue qu'une matière
    if F is None:
        return None
    n = len(F["m"])
    ok = np.unpackbits(F["ok"], axis=1, count=F["I"].shape[1] * F["I"].shape[-1] ** 2).reshape(n, F["I"].shape[1], *F["I"].shape[-2:]).astype(bool)
    X = np.stack([np.concatenate([M._bloc((f, F["I"][:, :, c:c + 1], ok, F["pur"], F["l"], F["v"], F["J"])) for f in (M._residu, M._sens)], 1) for c in range(3)], 1)
    vu = (ok & F["pur"][:, None])[:, :, None]
    clair = (F["I"].astype(np.float32) * vu).sum((1, 3, 4)) / (vu * F["l"][:, :, 2, None, None, None].clip(0.05)).sum((1, 3, 4)).clip(1e-6)
    return F["m"] - 1, X, F["v"][:, 2], np.log(clair.clip(1e-4))


def decrire_un(objet, a, ex):
    from labo.trame import empreinte

    d = a.pieces / objet / "3d"
    with np.load(d / f"{objet}_surface.npz") as z:
        l = z["matiere"].astype(np.int64)
    L = [r for r in ex.map(une_vue, [(objet, f, a.par) for f in sorted(d.glob(f"{objet}_*_v8.npz"))]) if r is not None]
    m, X, cos, clair = (np.concatenate([r[k] for r in L]) for k in range(4))
    vue = np.concatenate([np.full(len(r[0]), k) for k, r in enumerate(L)])
    ok = np.isfinite(X).all((1, 2))
    m, X, w, vue, clair = m[ok], X[ok], cos[ok] ** 2, vue[ok], clair[ok]
    K = int(l.max()) + 1
    p = np.bincount(m, w, K).clip(1e-9)
    moyenne = lambda V: np.stack([np.bincount(m, w * v, K) for v in V.reshape(len(V), -1).T], 1).reshape(K, *V.shape[1:]) / p.reshape(K, *[1] * (V.ndim - 1))
    x = moyenne(X)
    s = np.sqrt((moyenne(X**2) - x**2).clip(0) + 1e-12)
    a.sortie.mkdir(parents=True, exist_ok=True)
    np.savez(a.sortie / f"{objet}.npz", x=x, s=s, clarte=moyenne(clair), n=np.bincount(m, minlength=K), vues=np.array([len(np.unique(vue[m == k])) for k in range(K)]), pieces=empreinte(l))
    print(f"{objet:15s} {K:4d} pièces, {len(m)} fenêtres, {(np.bincount(m, minlength=K) >= 5).mean():.0%} des pièces en ont cinq", flush=True)


def distance(z, sigma):
    """(Distance entre pièces, écart de clarté là où elle est lue) [K, K]. Les deux couleurs, une par pièce, où les clartés se ressemblent le plus. `sigma` [D] : écart ordinaire entre deux pièces d'une même matière."""
    x, c = z["x"] / sigma, z["clarte"]
    K = len(x)
    ecart = np.abs(c[:, None, :, None] - c[None, :, None, :]).reshape(K, K, 9)
    k = ecart.argmin(-1)
    i, j = np.mgrid[:K, :K]
    d = ((x[i, k // 3] - x[j, k % 3]) ** 2).mean(-1)
    return np.sqrt(d), ecart.min(-1)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("commande", choices=("decrire",))
    p.add_argument("pieces", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--objets", type=lambda x: x.split(","), required=True)
    p.add_argument("--par", type=int, default=8, help="fenêtres par pièce et par vue, au plus")
    p.add_argument("--fils", type=int, default=4)
    a = p.parse_args(argv)
    assert "straw_hat" not in a.objets, "straw_hat ne se lit pas ici"
    for o in a.objets:
        if not (a.sortie / f"{o}.npz").exists():
            with ProcessPoolExecutor(a.fils) as ex:  # neuf à chaque objet : la mémoire d'un gros maillage se libère
                decrire_un(o, a, ex)


if __name__ == "__main__":
    principal()
