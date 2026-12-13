"""E033 : E027 et E031 avec un diffus retiré par construction sans laisser passer la couleur.

Défaut d'E031 (fiche E031) : un lobe très large, à amplitude libre par canal, absorbe l'écart entre le vrai diffus et
la forme retirée. Cet écart est proportionnel à l'albédo, donc la couleur entre dans la décision (`lego` coupé en 3).
Deux changements, rien d'autre :

1. plus de formes de diffus retirées par vue, chacune avec un coefficient libre par point, par vue et par canal
   (`lobes.formes_diffus` : rasant, rétrodiffusion, n·l). Un coefficient libre par canal ne peut rien laisser de la
   couleur dans ce qui reste
2. amplitude du lobe commune aux trois canaux (`lobes.GRIS`) : le reflet d'un diélectrique est gris, la couleur ne
   peut plus passer par le lobe

Coût connu, accepté : la couleur du reflet d'un métal (Q14, or contre acier) n'est plus vue. Elle devra revenir par
une hypothèse « métal » séparée, sans diffus, et non par une amplitude libre pour tous les points.
"""

from contextlib import contextmanager

from matseg import lobes, placebo

FORMES = ("rasant", "retro", "nl")
# E034 : diffus de Lambert à normale libre par vue (E033 laissait passer l'effet coloré d'une normale fausse)
FORMES_E034 = ("lambert_libre", "rasant", "retro")


@contextmanager
def diffus_invariant(formes=FORMES):
    avant = lobes.FORMES_DIFFUS, lobes.GRIS
    lobes.FORMES_DIFFUS, lobes.GRIS = formes, True
    try:
        yield
    finally:
        lobes.FORMES_DIFFUS, lobes.GRIS = avant


def segmenter_lobes(d):
    with diffus_invariant():
        return lobes.segmenter(d)


def segmenter_regions(d):
    with diffus_invariant():
        return placebo.segmenter_regions(d)


def segmenter_lobes_e034(d):
    with diffus_invariant(FORMES_E034):
        return lobes.segmenter(d)


def segmenter_regions_e034(d):
    with diffus_invariant(FORMES_E034):
        return placebo.segmenter_regions(d)
