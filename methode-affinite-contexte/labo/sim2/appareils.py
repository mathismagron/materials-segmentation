"""Loi v8, « appareils » (E231) : la même scène photographiée par un second appareil tiré au hasard.

`rearmer(desc, graine)` rend une copie de la description où seuls changent les lampes, la prise de vue, le support et parfois la finesse. Objet, matières, caméras et poses de référence restent
ceux de la première : toute différence entre les deux lectures vient de l'appareil. Rien n'est tiré dans le hasard de l'usine, donc la première scène reste celle d'avant.

Genres : `sphere` et `portique` ont des lampes FIXES dans la pièce, jusqu'à 175 degrés de la caméra. `large` : lampes liées à la caméra, jusqu'à 150 degrés. `lointaines` : fixes, à plusieurs mètres.
`rares` : 5 à 12 lampes fixes. `desc["lampes_fixes"]` dit à `mesurer` que `led_pos` est dans le repère de l'objet.
"""

import math
import random

import numpy as np

GENRES = {"sphere": 0.40, "portique": 0.15, "large": 0.15, "lointaines": 0.12, "rares": 0.18}


def _reparties(n, h, bas, tour=0.35):
    """`n` directions presque régulières sur la sphère, au-dessus de l'élévation `bas` (degrés), un peu bousculées."""
    z0 = math.sin(math.radians(bas))
    z = z0 + (1 - z0) * (np.arange(n) + 0.5) / n
    a = np.arange(n) * math.pi * (3 - 5**0.5) + h.uniform(0, 6.28)
    d = np.stack([np.sqrt(1 - z**2) * np.cos(a), np.sqrt(1 - z**2) * np.sin(a), z], 1) + tour / n**0.5 * h.normal(size=(n, 3))
    return d / np.linalg.norm(d, axis=1, keepdims=True)


def lampes(alea, h, genre, dist, rayon, support):
    """Positions [L, 3], axes, exposants, intensités, et si elles sont fixes dans le repère de l'objet."""
    bas = 4.0 if support else alea.choice([-50.0, -35.0, 0.0])
    fixe = genre != "large"
    if genre == "sphere":
        d = _reparties(alea.randint(16, 40), h, bas)
    elif genre == "rares":
        d = _reparties(alea.randint(5, 12), h, max(bas, -20.0), 0.8)
    elif genre == "lointaines":
        d = _reparties(alea.randint(10, 32), h, max(bas, 0.0), 0.6)
    elif genre == "portique":  # quelques arcs, comme les dômes à appareils multiples
        n_arcs, d = alea.randint(2, 5), []
        for a in alea.uniform(0, 6.28) + 2 * math.pi * np.arange(n_arcs) / n_arcs:
            for e in np.radians(np.linspace(max(bas, 6.0), 88, alea.randint(5, 9))):
                d.append([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
        d = np.array(d)
    else:  # liées à la caméra, autour de l'axe de visée : l'objet est en (0, 0, dist)
        n = alea.randint(16, 40)
        t, f = np.radians(alea.uniform(95, 150)) * np.sqrt(h.uniform(size=n)), h.uniform(0, 6.28, n)
        d = np.stack([np.sin(t) * np.cos(f), np.sin(t) * np.sin(f), -np.cos(t)], 1)
    if fixe and support:  # aucune lampe sous le plan de l'objet
        d[:, 2] = np.maximum(d[:, 2], 0.05)
        d = d / np.linalg.norm(d, axis=1, keepdims=True)
    r = (alea.uniform(2500, 8000) if genre == "lointaines" else max(1.6 * rayon, dist * alea.uniform(0.6, 1.4))) * (1 + 0.05 * h.normal(size=len(d)))
    r = np.maximum(r, 1.35 * rayon)
    pos = d * r[:, None] + (0 if fixe else np.array([0, 0, dist]))
    axe = -d + 0.06 * h.normal(size=d.shape)
    mu = np.full(len(d), alea.choice([0.0, 0.0, 1.0]))
    I0 = r**2 * 0.07 * alea.uniform(0.7, 1.4) * np.exp(alea.choice([0.05, 0.15, 0.3]) * h.normal(size=len(d)))
    return pos, axe / np.linalg.norm(axe, axis=1, keepdims=True), mu, I0, fixe


def rearmer(desc, graine, genre=None):
    """La même scène sous un autre appareil."""
    from labo.sim2.usine import prise_de_vue

    alea, h = random.Random(f"appareil {graine}"), np.random.default_rng([2310, graine])
    genre = genre or alea.choices(list(GENRES), list(GENRES.values()))[0]
    d = dict(desc)
    C = np.asarray(desc["C"])
    dist, rayon = float(np.linalg.norm(C, axis=1).mean()), desc["cote"] / 2.06 * desc["pas"]
    if genre in ("sphere", "large") and alea.random() < 0.6:
        d["support"] = None
    pos, axe, mu, I0, fixe = lampes(alea, h, genre, dist, rayon, d["support"])
    d.update(led_pos=pos.tolist(), led_axe=axe.tolist(), mu=mu.tolist(), I0=I0.tolist(), lampes_fixes=fixe, appareil=genre, sol_connu=d["support"] is not None)
    if alea.random() < 0.5:  # une autre finesse, sans changer le cadrage
        s = math.exp(alea.uniform(math.log(0.6), math.log(1.3)))
        d.update(cote=int(desc["cote"] * s), focale=desc["focale"] * s, pas=desc["pas"] / s)
    p = prise_de_vue(alea, h, d, False)
    p["expo"] = math.exp(alea.uniform(math.log(0.5), math.log(2.5)))
    if alea.random() < 0.45:
        p["octets"] = alea.choice([1.0, 2.2])  # photo 8 bits : exposant de sa courbe
    if alea.random() < 0.5:  # maillage reconstruit au lieu d'un scan
        p["maillage_mm"], p["maillage_echelle"], p["arrondi"] = alea.uniform(0.08, 0.35), alea.uniform(8, 40), alea.randint(2, 6)
        p["facette_mm"], p["facette_deg"] = alea.uniform(0.4, 1.2), alea.uniform(2, 9)
    if "bruit_couleur" in (desc.get("prise") or {}):
        p["bruit_couleur"] = desc["prise"]["bruit_couleur"]
    d["prise"] = p
    return d
