"""États d'une surface réelle : ce qui change d'un point à l'autre dans une même matière, toujours avec la même étiquette.

Mesuré sur la cafetière de MARTINE (E085, chantier moka), poses et LED de réglage. Un poli réel se décrit par trois termes, pas par une rugosité :

- un **coeur** presque miroir (rugosité de 0,06 à 0,13), clair (F0 de 0,8 à 0,97 pour l'aluminium) et presque neutre, qui reflète les pièces voisines
- un **halo** large (rugosité de 0,5 à 0,6), de 5 à 50 % du reflet, plus bleu que le coeur : rayures, oxyde et grain trop fins pour l'image
- une **ondulation** de 0,2 à 2 degrés, qui étale et brise le reflet sans l'éteindre

D'un point à l'autre, c'est surtout le poids du halo qui change : écart-type de 0,25 à 0,55 en logarithme. Le traceur le lit dans le huitième canal des tuiles et dans `geo["halo"]`.

Trois entrées, sans aucun objet recopié :
    poli(alea, m)                          matière `m` de `matieres.substance`, réécrite en coeur et halo
    fabriquer(nom, graine)                 une tuile d'état (couche B), référence ("etat", nom, graine) dans `matieres._tuile` et `banque.py`
    lent(alea, h, P, N, arete, taille)     variation lente aux coins des faces : {"halo", "r", "f0"} en logarithme
Contrôle visuel : python -m labo.sim2.etats <image.png>
"""

import math
import zlib

import numpy as np

from labo.sim2.reliefs import F, _Atelier, _marche
from labo.sim2.tuile import Tuile

# Plages mesurées, élargies d'environ un tiers de chaque côté pour ne pas viser un seul objet
COEUR = (0.05, 0.16)         # rugosité du coeur
HALO = (0.42, 0.75)          # rugosité du halo
POIDS = (0.03, 0.55)         # part du halo
TEINTE = (0.5, 4.0)          # exposant : le halo suit la longueur d'onde à la puissance opposée. Mesuré : de 1 à 4 selon la pièce
BASE = (0.01, 0.09)          # part diffuse, rapportée à F0
ONDULATION = (0.2, 2.2)      # degrés
FIN = (0.04, 0.17)           # écart-type du ln du halo sous un demi-millimètre
OCTAVE = (0.02, 0.1)         # et par octave, de 0,5 à 8 mm
LENT = (0.08, 0.35)          # et au-delà
LUEUR = (5e-5, 1.2e-3)       # `desc["lueur"]` : part de l'éclairement que renvoie la pièce. Mesuré : 2e-4 à 7e-4 dans la chambre noire de MARTINE
NOMS, _FABRIQUES = {}, {}
POLIS = "metal plastique ceramique pierre"


def _etat(sur, description):
    def poser(f):
        NOMS[f.__name__], _FABRIQUES[f.__name__] = ("etat", tuple(sur.split()), description), f
        return f
    return poser


def fabriquer(nom, graine, n=1024):
    """La tuile d'état `nom`, toujours la même pour une graine. Le halo entraîne la base diffuse avec lui (corrélation mesurée de 0,3 à 0,8)."""
    genre, sur, description = NOMS[nom]
    a = _Atelier(np.random.default_rng([zlib.crc32(b"etat-" + nom.encode()), int(graine)]), n)
    d = _FABRIQUES[nom](a)
    centre = lambda x: (x - x.mean((0, 1), dtype=np.float64)).astype(F)
    w = centre(np.clip(centre(d["w"]), -2.5, 2.5))
    c = np.repeat(F(a.u(0.3, 0.7)) * w[..., None], 3, 2)
    if "c" in d:
        c = c + d["c"]
    return Tuile(nom=f"{nom}-{graine}", famille=description, cote=float(a.cote), h=centre(d["h"]) if "h" in d else None, r=centre(d["r"]) if "r" in d else None, c=centre(c), w=w,
                 s=np.minimum(d["s"], 0).astype(F) if "s" in d else None, periode=float(d["periode"]), genre=genre, sur=sur)


# ------------------------------------------------------------------------------------------------ outils

def _grain(a, force=1.0, fil=None, axe=0):
    """Fond commun à toute surface réelle : un bruit presque égal à chaque octave, avec un surplus au plus fin."""
    x = F(force * a.u(*FIN)) * a.bruit(0.12, 0.6, 0.2, fil=fil, axe=axe)
    for lo, hi in ((0.6, 1.2), (1.2, 2.5), (2.5, 5), (5, 10)):
        x = x + F(force * a.u(*OCTAVE)) * a.bruit(lo, hi, 0.5, fil=None if fil is None else max(fil, 3 * hi), axe=axe)
    return x


def _onde(a, lo, hi, degres, fil=None, axe=0):
    """Ondulation : hauteur en mm dont la pente a l'écart-type voulu."""
    h = a.bruit(lo, hi, 1.5, fil=fil, axe=axe)
    p = np.sqrt((((np.roll(h, -1, 1) - h) ** 2).mean() + ((np.roll(h, -1, 0) - h) ** 2).mean()) / a.p**2)
    return h * F(math.tan(math.radians(degres)) / p)


def _rayures(a, nb, longueur, larg, angle=None, courbure=0.012):
    """Rayures : leur creux renvoie la lumière partout. Rend un masque de 0 à 1,3."""
    q = a.rng.uniform(0, 6.3, nb) if angle is None else a.rng.normal(angle, 0.12, nb)
    x, y, w = a.traits(*a.points(nb), q, a.rng.gamma(2, longueur / 2, nb).clip(1.5, 0.8 * a.cote), a.rng.normal(0, courbure, nb), 0.05, 0.3)
    return np.clip(a.lignes((x, y, w * a.rng.uniform(0.25, 1.1, (nb, 1)).astype(F)), larg), 0, 1.3)


# ------------------------------------------------------------------------------------------------ familles

@_etat("metal", "grain de fonderie voilé")
def fonderie_fine(a):
    a.grille(a.u(50, 90))
    g = a.bruit(0.3, 1.4, 0.4)
    return dict(w=_grain(a, 1.2) + F(a.u(0.06, 0.2)) * g, h=_onde(a, 0.25, 1.6, a.u(1, 5)), r=F(a.u(0, 0.12)) * g, periode=1)


@_etat(POLIS, "stries de polissage")
def stries_polissage(a):
    """Le corps de la cafetière : le grain y est de 1,3 à 2,7 fois plus long dans un sens."""
    a.grille(a.u(60, 110))
    fil = a.lu(4, 40)
    return dict(w=_grain(a, 1.1, fil=fil) + F(0.5) * _grain(a), h=_onde(a, 0.25, 3, a.u(0.2, 1.5), fil=fil), periode=2)


@_etat(POLIS, "poli usé et rayé")
def rayures_usage(a):
    """Le couvercle : fond poli, beaucoup de rayures fines, quelques-unes fortes. L'asymétrie du halo est positive."""
    a.grille(a.u(60, 110))
    s = a.cote**2 / 80**2
    sens = a.un(None, None, a.u(0, 3.1))
    m = F(a.u(0.2, 0.6)) * _rayures(a, int(a.lu(120, 900) * s), a.u(4, 14), a.u(0.04, 0.09), sens) + F(a.u(0.5, 1.4)) * _rayures(a, int(a.lu(6, 60) * s), a.u(5, 25), a.u(0.06, 0.18))
    return dict(w=_grain(a) + m, h=_onde(a, 2, 14, a.u(0.2, 1.2)), periode=5)


@_etat(POLIS, "chocs et piqûres claires")
def chocs(a):
    a.grille(a.u(60, 110))
    nb = int(a.lu(0.01, 0.12) * a.cote**2)
    x, y = a.points(nb)
    R = a.rng.lognormal(np.log(0.22), 0.5, nb).clip(0.1, 1.2)
    m = a.tampons(x, y, 1.6 * R, lambda k, dx, dy: _marche(np.hypot(dx, dy), 1.5 * R[k], 0.5 * R[k]))
    return dict(w=_grain(a) + F(a.u(0.6, 2)) * m, h=F(-0.03) * m + _onde(a, 2, 14, a.u(0.2, 1)), periode=3)


@_etat(POLIS, "taches mates et lustrées")
def taches_voile(a):
    a.grille(a.u(70, 120))
    q = a.bruit(5, 45, 1.2) + F(a.u(0.1, 0.35)) * a.bruit(0.5, 3, 0.4)
    b = a.u(0.2, 1.2)
    m = _marche(q, b, b + a.lu(0.7, 2.5))
    return dict(w=_grain(a) + F(a.un(1, 1, -1) * a.u(0.1, 0.55)) * m, h=_onde(a, 3, 15, a.u(0.2, 1.2)), s=F(-a.u(0, 0.12)) * m, periode=12)


@_etat(POLIS, "coulures séchées sur poli")
def coulures_poli(a):
    a.grille(a.u(80, 130))
    nb = int(a.u(5, 18))
    x, y = a.points(nb)
    t = a.traits(x, y, np.full(nb, np.pi / 2), a.rng.uniform(12, 0.8 * a.cote, nb), 0, 0.05, 0.03)
    w, l = a.lignes(t, a.u(0.6, 1.8), 0.4)
    plein, coeur = _marche(w, 0.2, 0.6), _marche(w, 0.55, 0.95)
    m = plein * (F(0.4) + F(0.6) * (1 - coeur)) * np.clip(1 + F(0.4) * a.bruit(1, 12, 0.6, fil=10, axe=0), 0.1, 2)
    return dict(w=_grain(a) + F(a.un(1, 1, -0.6) * a.u(0.4, 1.3)) * m, h=_onde(a, 3, 15, a.u(0.2, 1)), s=F(-a.u(0, 0.15)) * np.minimum(m, 1), periode=6)


@_etat(POLIS, "traces de doigts sur poli")
def doigts_poli(a):
    a.grille(a.u(70, 110))
    nb = int(a.u(3, 10)) + 1
    x, y = a.points(nb)
    q, A, B, pas = a.rng.uniform(0, 6.3, nb), a.rng.uniform(5, 7.5, nb), a.rng.uniform(7.5, 11.5, nb), a.rng.uniform(0.42, 0.6, nb)
    dose, etale = a.rng.uniform(0.3, 1, nb), a.rng.random(nb) < 0.4

    def doigt(k, dx, dy):
        c, s = np.cos(q[k]), np.sin(q[k])
        u, v = (dx * F(c) + dy * F(s)) / F(A[k]), (dy * F(c) - dx * F(s)) / F(B[k])
        crete = F(0.6) if etale[k] else F(0.3) + F(0.35) * (1 + np.sin(F(6.283 / pas[k]) * np.hypot(u * F(A[k]), v * F(0.8 * B[k]))))
        return F(dose[k]) * _marche(u * u + v * v, 1.0, 0.7) * crete
    m = a.tampons(x, y, 1.05 * B, doigt) * np.clip(F(0.8) + F(0.35) * a.bruit(1.5, 7), 0.05, 1.3)
    return dict(w=_grain(a) + F(a.u(0.5, 1.4)) * m, h=_onde(a, 3, 15, a.u(0.2, 1)), s=F(-a.u(0.02, 0.15)) * np.minimum(m, 1), periode=0.5)


@_etat("metal", "oxydation légère")
def oxyde_leger(a):
    """Voile qui diffuse et teinte un peu le reflet. Le métal garde son niveau et sa couleur moyenne."""
    a.grille(a.u(70, 120))
    q = a.bruit(4, 45, 1.2) + F(0.25) * a.bruit(0.8, 5, 0.6)
    m = _marche(q, -1.2, 2.2)
    p = _marche(a.bruit(0.4, 2, 0.3) + F(0.6) * q, 1.8, 2.8)
    return dict(w=_grain(a) + F(a.u(0.4, 1.2)) * m + F(a.u(0.2, 0.8)) * p, h=_onde(a, 2, 14, a.u(0.2, 1.5)), s=F(-a.u(0.03, 0.25)) * m - F(0.15) * p, periode=15)


# ------------------------------------------------------------------------------------------------ matière et variations lentes

def poli(alea, m, proba=0.6):
    """Réécrit une fois sur `proba` une matière lisse en coeur et halo. Ne touche ni à la substance ni à son étiquette.

    `alea` : random.Random. `m` : fiche de `matieres.substance`. Le F0 du métal garde sa teinte et remonte vers celui de la substance : un métal terni garde un coeur clair, c'est son
    halo qui grandit. À appeler avant `matieres.separables`, qui compare les reflets obtenus."""
    if alea.random() > proba or not (m["metal"] or m["r"] < 0.35 and m["sur"] in POLIS.split()):
        return m
    log = lambda b: math.exp(alea.uniform(math.log(b[0]), math.log(b[1])))
    m = dict(m)
    m["r"] = log(COEUR)
    m["ratio2"], m["w2"] = alea.uniform(*HALO) / m["r"], log(POIDS)
    if m["metal"]:
        from labo.sim2.matieres import METAUX

        k = alea.uniform(0.8, 1.02)
        m["f0"] = [min(0.98, k * x) for x in METAUX[m["nom"]]]
        m["fond"], m["halo_n"] = log(BASE), alea.uniform(*TEINTE)
    return m


def etat(alea, sur):
    """Référence d'une tuile d'état pour cette substance, ou rien."""
    from labo.sim2.banque import VARIANTES

    k = [n for n, (_, s, _) in NOMS.items() if sur in s]
    return ("etat", alea.choice(k), alea.randrange(VARIANTES)) if k else None


def lueur(alea):
    """Lueur de la pièce pour une scène : à mettre dans `desc["lueur"]`. Un métal poli la montre là où aucune LED ne s'y reflète."""
    return math.exp(alea.uniform(*map(math.log, LUEUR))) if alea.random() < 0.8 else 0.0


def lent(alea, h, P, N, arete, taille):
    """Variation lente du halo aux points `P` [n, 3] (mm), de normale `N`. `arete` : [n] de 0 à 1, ou rien. Rend des logarithmes [n], bornés pour qu'aucune zone ne passe pour une autre matière."""
    from labo.sim2.usine import bruit

    s = alea.uniform(*LENT)
    x = s * bruit(h, taille * alea.uniform(0.05, 0.6), 3, alea.choice([1, 1, 1, 4]))(P)
    r, f0 = 0.3 * s * bruit(h, taille * alea.uniform(0.1, 0.6), 2)(P), np.zeros(len(P))
    if alea.random() < 0.35:  # une face ou un côté plus frotté que les autres : la limite suit l'orientation de la surface
        d = h.normal(size=3)
        x = x + alea.uniform(-0.6, 0.6) * np.clip(4 * (N @ (d / np.linalg.norm(d)) - alea.uniform(-0.2, 0.7)), 0, 1)
    if arete is not None and alea.random() < 0.4:  # arêtes polies par l'usage : moins de halo
        x = x - alea.uniform(0.3, 1.5) * np.clip(2 * arete, 0, 1)
    if alea.random() < 0.3:  # le bas ou le haut, sali ou lavé
        z = (P[:, 2] - P[:, 2].min()) / max(np.ptp(P[:, 2]), 1e-6)
        x = x + alea.uniform(-0.5, 0.7) * np.exp(-(((z - alea.choice([0.0, 1.0])) / alea.uniform(0.08, 0.35)) ** 2))
        f0 = f0 - alea.uniform(0, 0.08) * z
    x = np.clip(x - x.mean(), -0.9, 0.9)
    return {"halo": x.astype(np.float32), "r": np.clip(r, -0.25, 0.25).astype(np.float32), "f0": f0.astype(np.float32)}


if __name__ == "__main__":
    import sys

    from PIL import Image

    lignes = []
    for k in NOMS:
        l = []
        for g in range(6):
            t = fabriquer(k, g, 512)
            i = np.floor((np.arange(150) + 0.5) * 0.3 / t.cote * 512).astype(int) % 512
            l.append(np.pad(np.clip(110 * np.exp(0.8 * t.w[np.ix_(i, i)]), 0, 255), 2))
        lignes.append(np.hstack(l))
    Image.fromarray(np.vstack(lignes).astype(np.uint8)).save(sys.argv[1])
