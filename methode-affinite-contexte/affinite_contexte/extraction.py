"""Cache compact d'une scène pour une pose de référence : mesures par pixel et par cellule, sans aucune décision.

- Les pixels de la vue de référence gardent toutes leurs LED en pleine résolution (micro-relief).
- Les cellules (blocs de `q` x `q` pixels) portent les mesures des autres vues, prises au point 3D du centre.
- Ombres portées par lancer de rayons vers chaque LED.

Le simulateur (`simulateur.py`) produit exactement le même contenu, si bien que l'apprentissage et le réel passent
par les mêmes descripteurs (`descripteurs.py`).
"""

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy import ndimage

from .garde import GARDE_VERITE
from .lecture import charger_scene, charger_sphere, choisir_vues
from .plan import nom_cache
from .recoloration import recolorer_exr

ECHELLE = 64.0  # les mesures sont gardées en demi-flottants, loin des valeurs dénormalisées
CELLULES_MAX = 80_000
SATURATION = 0.90
MARGE = 4


def _cadre(masque, marge):
    y, x = np.nonzero(masque)
    return (max(y.min() - marge, 0), min(y.max() + 1 + marge, masque.shape[0]),
            max(x.min() - marge, 0), min(x.max() + 1 + marge, masque.shape[1]))


def _leds_monde(scene, k):
    return scene.leds_monde(k)


def _pile(scene, k, cadre):
    """`scene.pile`, gardée en mémoire d'une vue de référence à la suivante. `CACHE_PILES` : Gio au plus, rien par défaut. Chaque pose sert à une dizaine de références : sans cela, ses photos se relisent autant de fois."""
    place = float(os.environ.get("CACHE_PILES") or 0) * 2**30
    if not place:
        return scene.pile(k, cadre)
    garde = scene.__dict__.setdefault("_piles", {})
    y0, y1, x0, x1 = cadre
    if k not in garde:
        a, b, c, d = _cadre(scene.masque(k), MARGE + 8)
        p, m = scene.pile(k, (a, b, c, d))
        while garde and sum(x[1].nbytes + x[2].nbytes for x in garde.values()) + p.nbytes + m.nbytes > place:
            garde.pop(next(iter(garde)))
        garde[k] = (a, b, c, d), p, m
    (a, b, c, d), p, m = garde[k] = garde.pop(k)  # la dernière lue sort la dernière
    if y0 < a or y1 > b or x0 < c or x1 > d:
        return scene.pile(k, cadre)
    s = np.s_[:, y0 - a:y1 - a, x0 - c:x1 - c]
    return p[s].copy(), m[s].copy()


def _moyenne_locale(pile, q):
    """`uniform_filter` de côté `q` sur chaque photo, bords répétés. Par OpenCV, vingt fois plus vite, à l'arrondi près."""
    if not os.environ.get("CACHE_PILES"):
        return ndimage.uniform_filter(pile, (1, q, q, 1), mode="nearest")
    import cv2

    with ThreadPoolExecutor(8) as ex:
        return np.stack(list(ex.map(lambda x: cv2.blur(x, (q, q), anchor=(q // 2, q // 2), borderType=cv2.BORDER_REPLICATE), pile)))


def _eclaires(scene, k, points, normales):
    """[N, LED] : vrai si la LED est utilisable, devant la face et non occultée."""
    sources, _ = _leds_monde(scene, k)
    ok = np.zeros((len(points), len(sources)), bool)
    for j, s in enumerate(sources):
        if scene.exclues[k, j] or s @ scene.haut < scene.sol:  # LED écartée, ou sous le plateau
            continue
        l = s - points
        d = np.linalg.norm(l, axis=1)
        l /= d[:, None]
        i = np.flatnonzero((l * normales).sum(1) > 0.02)
        occ = scene.rayons.occulte(points[i] + 0.05 * normales[i], l[i], d[i] - 0.5)
        ok[i[~occ], j] = True
    return ok


def _indirect(scene, vues, points, normales, grille, h, w, origine, q_px, pas=4, rayons=24, graine=0):
    """Rebonds sur l'objet, calculés en un point par bloc de `pas` x `pas` cellules.

    Un rayon qui touche une surface vue par la caméra de référence garde le numéro de la cellule touchée : sa lumière se
    lira dans les images. Pour les autres, on calcule l'irradiance sur pi reçue avec un albédo de 1.
    """
    case = (grille // w // pas) * -(-w // pas) + grille % w // pas
    cases, rep = np.unique(case, return_index=True)
    p, n = points[rep], normales[rep]
    alea = np.random.default_rng(graine).normal(size=(len(rep), rayons, 3))
    alea /= np.linalg.norm(alea, axis=2, keepdims=True)
    d = n[:, None] + 0.999 * alea  # directions en cosinus autour de la normale
    d = (d / np.linalg.norm(d, axis=2, keepdims=True)).reshape(-1, 3)
    o = np.repeat(p + 0.05 * n, rayons, 0)
    face, t = scene.rayons.premier(o, d)
    i = np.flatnonzero((face >= 0) & (t > 0.05))
    ferme = np.bincount(i // rayons, minlength=len(rep)) / rayons
    q = o[i] + d[i] * t[i, None]
    m = scene.rayons.normales(face[i])
    m[(m * d[i]).sum(1) > 0] *= -1
    # Cellule de la vue de référence qui montre le point touché
    x, y, z = scene.projeter(vues[0], q)
    u = np.floor((x + 0.5 - origine[1]) / q_px).astype(int)
    r = np.floor((y + 0.5 - origine[0]) / q_px).astype(int)
    dedans = (u >= 0) & (u < w) & (r >= 0) & (r < h)
    table = np.full(h * w, -1)
    table[grille] = np.arange(len(grille))
    cel = np.where(dedans, table[np.where(dedans, r * w + u, 0)], -1)
    ecart = np.linalg.norm(points[cel] - q, axis=1)
    cel = np.where((cel >= 0) & (ecart < 5 * q_px * z / scene.focale(vues[0])), cel, -1)
    touchees = np.full(len(o), -1, np.int32)
    touchees[i] = cel
    i, q, m = i[cel < 0], q[cel < 0], m[cel < 0]
    recu = np.zeros((len(rep), len(vues), len(scene.leds["I0"])), np.float32)
    for v, k in enumerate(vues):
        sources, axes = _leds_monde(scene, k)
        vu = _eclaires(scene, k, q, m)
        for j, s in enumerate(sources):
            l = s - q
            r = np.linalg.norm(l, axis=1)
            l /= r[:, None]
            e = scene.leds["I0"][j] * np.maximum(-(l @ axes[j]), 0) ** scene.leds["mu"][j] / r**2
            recu[:, v, j] = np.bincount(i // rayons, e * vu[:, j] * np.maximum((l * m).sum(1), 0), len(rep)) / rayons
    return cases, ferme, recu / np.pi, touchees.reshape(len(rep), rayons)


def _bilineaire(pile, x, y):
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    a, b = (x - x0).astype(np.float32), (y - y0).astype(np.float32)
    poids = (((1 - a) * (1 - b), y0, x0), (a * (1 - b), y0, x0 + 1), ((1 - a) * b, y0 + 1, x0), (a * b, y0 + 1, x0 + 1))
    forme = (1, -1) + (1,) * (pile.ndim - 3)
    return sum(p.reshape(forme) * pile[:, yy, xx] for p, yy, xx in poids)


def extraire(scene, reference, n_vues=8, recoloration=None):
    masque = scene.masque(reference)
    vues = choisir_vues(scene, reference, n_vues)
    n_px = int(masque.sum())
    q = max(1, int(np.ceil(np.sqrt(n_px / CELLULES_MAX))))
    y0, y1, x0, x1 = _cadre(masque, MARGE)
    h, w = -(-(y1 - y0) // q), -(-(x1 - x0) // q)
    y1, x1 = y0 + h * q, x0 + w * q
    toile = np.zeros((h * q, w * q), bool)
    interieur = masque[y0:y1, x0:x1]
    toile[:interieur.shape[0], :interieur.shape[1]] = interieur

    # Points de surface vus par chaque pixel
    py, px = np.nonzero(toile)
    d = scene.directions(reference, px + x0, py + y0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    face, t = scene.rayons.premier(np.broadcast_to(scene.C[reference], d.shape), d)
    touche = face >= 0
    points = np.where(touche[:, None], scene.C[reference] + d * np.where(touche, t, 0)[:, None], 0)
    normales = np.zeros_like(points)
    normales[touche] = scene.rayons.normales(face[touche])
    if scene.sphere:
        normales[touche] = (points[touche] - scene.sphere[0]) / scene.sphere[1]
    normales[(normales * d).sum(1) > 0] *= -1

    hauteur, largeur = scene.taille(reference)
    pile, brut = _pile(scene, reference, (y0, min(y1, hauteur), x0, min(x1, largeur)))
    if recoloration:
        pile = recolorer_exr(pile, toile[:pile.shape[1], :pile.shape[2]], recoloration)
        brut = pile.max(axis=-1)
    mesures = pile[:, py, px].transpose(1, 0, 2)
    ok = np.zeros(mesures.shape[:2], bool)
    ok[touche] = _eclaires(scene, reference, points[touche], normales[touche])
    ok &= brut[:, py, px].T < SATURATION
    del pile, brut

    # Cellules : pixel touché le plus proche du centre du bloc
    cible = (q - 1) / 2
    ecart = (py % q - cible) ** 2 + (px % q - cible) ** 2 + 1e6 * ~touche
    cellule = (py // q) * w + px // q
    ordre = np.lexsort((ecart, cellule))
    cellules, premiers = np.unique(cellule[ordre], return_index=True)
    rep = ordre[premiers]
    pc, nc, tc = points[rep], normales[rep], touche[rep]

    n_led = mesures.shape[1]
    autres = np.zeros((len(rep), len(vues) - 1, n_led, 3), np.float16)
    ok_autres = np.zeros((len(rep), len(vues) - 1, n_led), bool)
    for v, k in enumerate(vues[1:]):
        u, r, z = scene.projeter(k, pc)
        m = scene.masque(k)
        vers = scene.C[k] - pc
        dist = np.linalg.norm(vers, axis=1)
        vers /= dist[:, None]
        vis = tc & (z > 0) & ((vers * nc).sum(1) > 0.05)
        vis &= (u >= 1) & (u < scene.taille(k)[1] - 2) & (r >= 1) & (r < scene.taille(k)[0] - 2)
        i = np.flatnonzero(vis)
        ui, ri = np.floor(u[i]).astype(int), np.floor(r[i]).astype(int)
        i = i[m[ri, ui] & m[ri, ui + 1] & m[ri + 1, ui] & m[ri + 1, ui + 1]]
        i = i[~scene.rayons.occulte(pc[i] + 0.05 * nc[i], vers[i], dist[i] - 0.5)]
        if not len(i):
            continue
        cadre = _cadre(m, 2)
        pile, brut = _pile(scene, k, cadre)
        if recoloration:
            pile = recolorer_exr(pile, m[cadre[0]:cadre[1], cadre[2]:cadre[3]], recoloration)
            brut = pile.max(axis=-1)
        if q > 1:
            pile = _moyenne_locale(pile, q)
        x, y = u[i] - cadre[2], r[i] - cadre[0]
        x, y = np.clip(x, 0, pile.shape[2] - 1.001), np.clip(y, 0, pile.shape[1] - 1.001)
        val = _bilineaire(pile, x, y).transpose(1, 0, 2)
        sat = np.maximum.reduce([brut[:, np.floor(y).astype(int) + a, np.floor(x).astype(int) + b]
                                 for a in (0, 1) for b in (0, 1)]).T
        autres[i, v] = val * ECHELLE
        ok_autres[i, v] = _eclaires(scene, k, pc[i], nc[i]) & (sat < SATURATION)
        del pile, brut

    leds = [_leds_monde(scene, k) for k in vues]
    cases, ferme, recu, touchees = _indirect(scene, vues, np.where(tc[:, None], pc, scene.centre), nc, cellules, h, w,
                                             (y0, x0), q)
    return {
        **({"gardees": ~scene.exclues[vues]} if os.environ.get("LAMPES_ANGLE") else {}),  # le canal de cavité ne moyenne que les lampes gardées par la règle d'angle
        "indirect_cases": cases.astype(np.int32), "indirect_ferme": ferme.astype(np.float32), "indirect": recu,
        "indirect_touchees": touchees,
        "forme": np.array([h, w, q]), "origine": np.array([y0, x0]), "vues": np.array(vues),
        "image": np.array(scene.taille(reference)),
        "px": np.stack([py, px], 1).astype(np.int32), "touche": touche,
        "points": points.astype(np.float32), "normales": normales.astype(np.float32),
        "mesures": (mesures * ECHELLE).astype(np.float16), "ok": np.packbits(ok, axis=1),
        "cellules": cellules.astype(np.int32), "rep": rep.astype(np.int32),
        "autres": autres, "ok_autres": np.packbits(ok_autres.reshape(len(rep), -1), axis=1),
        "cameras": scene.C[vues], "led_pos": np.stack([a for a, _ in leds]), "led_axe": np.stack([b for _, b in leds]),
        "led_mu": scene.leds["mu"], "led_I0": scene.leds["I0"], "Rref": scene.R[reference],
        "pas_mm": np.array(np.median(t[touche]) / scene.focale(reference)), "n_led": np.array(n_led), "face": face[rep].astype(np.int32), "face_px": face.astype(np.int32),
    }


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("jeu")
    p.add_argument("nom")
    p.add_argument("tier")
    p.add_argument("--poses", type=int, nargs="+", default=[0])
    p.add_argument("--vues", type=int, default=8)
    p.add_argument("--recolorations", nargs="*", default=[])
    p.add_argument("--sortie", type=Path, default=Path("runs/caches"))
    a = p.parse_args(argv)
    a.sortie.mkdir(parents=True, exist_ok=True)
    with GARDE_VERITE:
        scene = charger_sphere(a.nom) if a.jeu == "sphere" else charger_scene(a.jeu, a.nom, a.tier)
        for reference in a.poses:
            for r in [None, *a.recolorations]:
                debut = time.time()
                c = extraire(scene, reference, a.vues, r)
                chemin = a.sortie / (nom_cache(a.nom, a.tier, reference, a.vues, r) + ".npz")
                np.savez(chemin, **c)
                print(json.dumps({"cache": chemin.name, "vues": c["vues"].tolist(), "forme": c["forme"].tolist(),
                                  "cellules": len(c["cellules"]), "Mo": round(chemin.stat().st_size / 1e6, 1),
                                  "s": round(time.time() - debut, 1)}), flush=True)
    assert GARDE_VERITE.verite_open_count == 0


if __name__ == "__main__":
    principal()
