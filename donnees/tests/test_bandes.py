"""Une bande étroite et bruitée sur un plan : le tracé la suit sans l'élargir."""

from types import SimpleNamespace

import numpy as np

from donnees import bandes


def test_une_bande_bruitee_garde_sa_largeur():
    h = np.random.default_rng(0)
    x, y = (a.ravel() for a in np.meshgrid(np.arange(0, 20, 0.25), np.arange(0, 20, 0.25)))
    p = np.stack([x, y, 0 * x], 1) + np.r_[0.05, 0.05, 0] * h.normal(size=(len(x), 3))
    surface = SimpleNamespace(position=p, normale=np.tile([0.0, 0, 1], (len(p), 1)))
    travers = (p[:, 0] - p[:, 1]) / np.sqrt(2)  # une bande de 1,2 mm en diagonale
    vraie = np.abs(travers) < 0.6
    valeur = vraie + h.normal(0, 0.35, len(p))
    trace = bandes.tracer(surface, valeur, 0.5, np.ones(len(p), bool), p, surface.normale)
    milieu = (np.abs(travers) < 8) & (p[:, :2].min(1) > 2) & (p[:, :2].max(1) < 18)
    assert (trace != vraie)[milieu].mean() < 0.5 * ((valeur > 0.5) != vraie)[milieu].mean()
    assert abs(trace[milieu].sum() / vraie[milieu].sum() - 1) < 0.15
