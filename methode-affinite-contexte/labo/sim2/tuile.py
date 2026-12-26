"""Tuile : un détail fin de surface, carré et périodique, lu de la même façon par Blender (`rendre.py`) et par notre traceur (`traceur.py`).

Une matière porte au plus deux tuiles. La couche A est son relief propre (trame, grain, veinage). La couche B est son état (rayures, traces, dépôt), pesée en
chaque point par un masque porté par le maillage. Les coordonnées (u, v) sont des millimètres sur la surface.

Convention des tableaux : `x[i, j]` se lit en v = (i + 0,5) / n * cote et u = (j + 0,5) / n * cote.
"""

from dataclasses import dataclass

import numpy as np


@dataclass
class Tuile:
    nom: str                    # identifiant unique, sert de recette avec `graine` et `params`
    famille: str                # famille visible à l'œil : « jersey », « cuir grainé », « métal brossé », « traces de doigts »...
    cote: float                 # mm
    h: np.ndarray = None        # [n, n] hauteur en mm, float32, moyenne nulle. Rien : pas de relief
    r: np.ndarray = None        # [n, n] logarithme du facteur sur la rugosité (celle de Blender, alpha = r^2), moyenne nulle
    c: np.ndarray = None        # [n, n, 3] logarithme du facteur sur la couleur diffuse, moyenne nulle
    s: np.ndarray = None        # [n, n] logarithme du facteur sur F0 (voile, oxyde, dépôt), 0 ou négatif
    w: np.ndarray = None        # [n, n] logarithme du facteur sur le poids du halo (second lobe), moyenne nulle : ce qui est trop fin pour l'image
    periode: float = 0.0        # mm, période ou taille dominante du motif
    creux: float = 0.0          # assombrissement des creux, 0 à 0,5
    genre: str = "relief"       # « relief » (couche A) ou « etat » (couche B)
    sur: tuple = ()             # substances qui peuvent la porter : metal, plastique, caoutchouc, cuir, tissu, bois, papier, ceramique, pierre, mousse...
    source: str = "procédural"
    licence: str = "CC0-1.0"
    page: str = ""

    def verifier(self):
        n = None
        for nom in ("h", "r", "c", "s", "w"):
            x = getattr(self, nom)
            if x is None:
                continue
            assert x.dtype == np.float32 and np.isfinite(x).all(), (self.nom, nom)
            assert x.shape[0] == x.shape[1] and x.shape[0] in (256, 512, 1024, 2048) and n in (None, x.shape[0]), (self.nom, nom, x.shape)
            n = x.shape[0]
            bord = np.abs(np.diff(np.concatenate([x[-1:], x[:1]]), axis=0)).mean() + 1e-9
            assert bord < 4 * np.abs(np.diff(x, axis=0)).mean() + 1e-6, (self.nom, nom, "pas périodique")
        assert n and self.cote > 0
        return self


def _spectre(n, cote):
    k = np.fft.fftfreq(n, cote / n)
    return np.hypot(k[:, None], k[None])


def filtrer(x, cote, pas):
    """Ce qu'un pixel carré de côté `pas` mm garde d'une carte périodique (moyenne sur le pixel)."""
    n = x.shape[0]
    k = np.fft.fftfreq(n, cote / n)
    g = np.sinc(k * pas)
    return np.fft.ifft2(np.fft.fft2(x) * g[:, None] * g[None]).real


def pentes(h, cote):
    p = cote / h.shape[0]
    return (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / (2 * p), (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / (2 * p)


def fiche(t, pas=0.3):
    """Ce que l'image en montre vraiment : pente totale, pente encore visible à `pas` mm par pixel, contraste de brillance et de couleur visibles."""
    d = {"nom": t.nom, "famille": t.famille, "cote": round(t.cote, 2), "periode": round(t.periode, 2)}
    if t.h is not None:
        a, b = pentes(t.h, t.cote)
        d["pente"] = float(np.sqrt((a**2 + b**2).mean()))
        d["pente_vue"] = float(np.sqrt((filtrer(a, t.cote, pas) ** 2 + filtrer(b, t.cote, pas) ** 2).mean()))
    if t.r is not None:
        d["brillance_vue"] = float(filtrer(t.r, t.cote, pas).std())
    if t.c is not None:
        d["couleur_vue"] = float(np.sqrt(sum(filtrer(t.c[..., k], t.cote, pas).var() for k in range(3)) / 3))
    if t.s is not None:
        d["voile_vu"] = float(filtrer(t.s, t.cote, pas).std())
    if t.w is not None:
        d["halo_vu"] = float(filtrer(t.w, t.cote, pas).std())
    return d


def apercu(t, pas=0.3, cote_px=160, rugosite=0.4, f0=0.04, albedo=0.4, metal=False, leds=((0.25, 0.1), (0.55, -0.35), (-0.75, 0.2)), agrandir=1, surech=4):
    """Une plaque plane de `cote_px` pixels de `pas` mm sous quelques LED (direction x, y du reflet), comme la photo la montre. Rend [LED] images RVB en 0..1."""
    m = surech
    x = (np.arange(cote_px * m) + 0.5) * pas / m
    n = next(v for v in (t.h, t.r, None if t.c is None else t.c[..., 0], t.s) if v is not None).shape[0]
    i = np.floor(x / t.cote * n).astype(int) % n
    lire = lambda a: a[np.ix_(i, i)]
    N = np.zeros((len(x), len(x), 3))
    N[..., 2] = 1
    if t.h is not None:
        a, b = pentes(t.h, t.cote)
        N[..., 0], N[..., 1] = -lire(a), -lire(b)
    N /= np.linalg.norm(N, axis=2, keepdims=True)
    al = np.clip((rugosite * np.exp(lire(t.r) if t.r is not None else 0.0)) ** 2, 1e-3, 1)
    rho = albedo * np.exp(np.stack([lire(t.c[..., k]) for k in range(3)], 2)) if t.c is not None else np.full((*N.shape[:2], 3), albedo)
    F = np.asarray(f0 if np.ndim(f0) else [f0] * 3) * (np.exp(lire(t.s))[..., None] if t.s is not None else 1.0)
    V, sortie = np.array([0, 0, 1.0]), []
    for lx, ly in leds:
        L = np.array([lx, ly, 1.0]) / np.sqrt(lx * lx + ly * ly + 1)
        H = (L + V) / np.linalg.norm(L + V)
        nl, nv, nh = (np.clip(N @ q, lim, 1) for q, lim in ((L, 0), (V, 0.05), (H, 0)))
        D = al**2 / (np.pi * (nh**2 * (al**2 - 1) + 1) ** 2)
        g = lambda c: 2 * c / (c + np.sqrt(al**2 + (1 - al**2) * c * c) + 1e-9)
        spec = (D * g(nl) * g(nv) / (4 * nv))[..., None] * F
        im = spec + (0 if metal else 1) * rho / np.pi * nl[..., None]
        im = im.reshape(cote_px, m, cote_px, m, 3).mean((1, 3)) * np.pi * 0.9
        im = np.clip(im, 0, 1) ** (1 / 2.2)
        sortie.append(np.repeat(np.repeat(im, agrandir, 0), agrandir, 1))
    return sortie
