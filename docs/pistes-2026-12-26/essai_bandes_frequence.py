"""Mini-essai idéal : que valent les bandes de fréquence du relief quand la surface est inclinée ou le relief faible ?

    python essai_bandes_frequence.py <dossier methode-affinite-contexte>     # numpy, torch, scikit-learn, une minute sur 4 coeurs

Plaque texturée, pentes parfaites plus un bruit blanc. Aucune image, aucun reflet, aucune ombre, aucune donnée du banc.
Trois descripteurs : `texture()` tel que le réseau le lit, puis 8 bandes de Fourier des mêmes pentes, dans l'image ou ramenées au plan
tangent par la normale connue. Deux mesures : l'AUC d'un classifieur (arbres, normale fournie) sur des tirages neufs, entre 0 et 60 degrés
d'inclinaison, et l'écart moyen entre deux lots en écarts types internes.
"""

import importlib.util
import math
import os
import sys
import types
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from types import SimpleNamespace

os.environ["OMP_NUM_THREADS"] = "1"
import numpy as np  # noqa: E402
import torch  # noqa: E402
from sklearn.ensemble import HistGradientBoostingClassifier  # noqa: E402
from sklearn.metrics import roc_auc_score  # noqa: E402

N, SUR, Q = 64, 3, 2  # pixels de côté, sous-pixels, pixels par cellule
CAS = ((0.24, 0.10, 0.01), (0.24, 0.03, 0.02), (0.49, 0.10, 0.01), (0.49, 0.03, 0.02))  # mm par pixel, pente, bruit
GRAINES, TIRAGES, TIRAGES_ECART = (0, 1, 2), 260, 120
HANN = np.outer(np.hanning(N), np.hanning(N))


def charger(dossier):
    """`descripteurs.py` de la méthode, sans ses dépendances de lecture d'images."""
    torch.set_num_threads(1)
    paquet = types.ModuleType("ac")
    paquet.__path__ = [os.path.join(dossier, "affinite_contexte")]
    calibration = types.ModuleType("ac.calibration")
    calibration.echelle_rvb = lambda: np.ones(3)
    sys.modules.update({"ac": paquet, "ac.calibration": calibration})
    spec = importlib.util.spec_from_file_location("ac.descripteurs", os.path.join(paquet.__path__[0], "descripteurs.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules["ac.descripteurs"] = module
    spec.loader.exec_module(module)
    return module.texture


def pentes(rng, genre, periode, pas, incl, pente, bruit):
    """Pentes [2, N, N] vues par la caméra, et direction de l'inclinaison dans l'image."""
    P, amp = periode * math.exp(rng.normal(0, 0.04)), pente * math.exp(rng.normal(0, 0.15))
    x = (np.arange(N * SUR) + 0.5) / SUR * pas - N * pas / 2
    Y, X = np.meshgrid(x, x, indexing="ij")
    phi, psi = rng.uniform(0, 2 * math.pi, 2)
    u, v = (X * math.cos(phi) + Y * math.sin(phi)) / math.cos(incl), -X * math.sin(phi) + Y * math.cos(phi)
    U, V = u * math.cos(psi) + v * math.sin(psi), -u * math.sin(psi) + v * math.cos(psi)
    if genre == "tissage":
        for _ in range(3):
            k, f = rng.normal(0, 1 / 12, 2), rng.uniform(0, 2 * math.pi)
            U = U + 0.12 * P * np.sin(2 * math.pi * (k[0] * U + k[1] * V) + f)
        a, b = 2 * math.pi * U / P + rng.uniform(0, 6.28), 2 * math.pi * V / P + rng.uniform(0, 6.28)
        g = np.stack([-np.sin(a) * np.cos(b), -np.cos(a) * np.sin(b)])
    else:  # grain isotrope de même période dominante
        g = np.zeros((2, *U.shape))
        for _ in range(24):
            k, t = math.sqrt(2) / P * math.exp(rng.normal(0, 0.3)), rng.uniform(0, 2 * math.pi)
            s = np.sin(2 * math.pi * k * (math.cos(t) * U + math.sin(t) * V) + rng.uniform(0, 2 * math.pi))
            g += np.stack([math.cos(t) * s, math.sin(t) * s])
    g *= amp / np.sqrt((g**2).sum(0).mean())
    return g.reshape(2, N, SUR, N, SUR).mean((2, 4)) + rng.normal(0, bruit, (2, N, N)), phi


def spectre(g, pas, incl, phi, tangent):
    """Logarithme de l'énergie des pentes dans 8 bandes radiales, de 1/16 à 3,1 cycles par mm."""
    F = (np.abs(np.fft.fft2((g - g.mean((1, 2), keepdims=True)) * HANN)) ** 2).sum(0) / (HANN**2).sum() / N**2
    f = np.fft.fftfreq(N, pas)
    FY, FX = np.meshgrid(f, f, indexing="ij")
    a, b = FX * math.cos(phi) + FY * math.sin(phi), -FX * math.sin(phi) + FY * math.cos(phi)
    r = np.hypot(a * (math.cos(incl) if tangent else 1), b)
    bords = np.geomspace(1 / 16, 0.75 / 0.24, 9)
    return [0.5 * math.log(F[(r >= i) & (r < j)].sum() + 3e-5) for i, j in zip(bords[:-1], bords[1:])]


def lot(texture, rng, genre, periode, cas, n, degres):
    pas, pente, bruit = cas
    c, yx = N // Q, np.indices((N, N)) // Q
    grille = SimpleNamespace(H=c, W=c, q=Q, px=torch.arange(N * N), grille=torch.arange(c * c), cellule=torch.as_tensor((yx[0] * c + yx[1]).ravel()))
    X = {"texture() actuel": [], "8 bandes, image": [], "8 bandes, plan tangent": []}
    for _ in range(n):
        incl = math.radians(rng.uniform(*degres))
        g, phi = pentes(rng, genre, periode, pas, incl, pente, bruit)
        normale = [math.cos(incl), math.cos(2 * phi) * math.sin(incl), math.sin(2 * phi) * math.sin(incl)]
        relief = torch.zeros(N * N, 6)
        relief[:, :2] = torch.as_tensor(g.reshape(2, -1).T, dtype=torch.float32)
        X["texture() actuel"].append(texture(relief, grille)[c // 2 * c + c // 2].tolist() + normale)
        X["8 bandes, image"].append(spectre(g, pas, incl, phi, False) + normale)
        X["8 bandes, plan tangent"].append(spectre(g, pas, incl, phi, True) + normale)
    return {k: np.array(v) for k, v in X.items()}


def auc(A, B):
    m = len(A) // 2
    y = np.r_[np.zeros(m), np.ones(m)]
    modele = HistGradientBoostingClassifier(max_iter=120, learning_rate=0.08, random_state=0).fit(np.r_[A[:m], B[:m]], y)
    return roc_auc_score(y, modele.predict_proba(np.r_[A[m:], B[m:]])[:, 1])


def ecart(A, B):
    A, B = A[:, :-3], B[:, :-3]
    return float(np.sqrt(((A.mean(0) - B.mean(0)) ** 2 / ((A.var(0) + B.var(0)) / 2 + 1e-12)).mean()))


def mesurer(tache):
    dossier, cas, graine = tache
    texture = charger(dossier)
    tirer = lambda i, genre, P, n, degres: lot(texture, np.random.default_rng([graine, i]), genre, P, cas, n, degres)
    t15, t20, t20b, g20 = (tirer(i, g, P, TIRAGES, (0, 60)) for i, (g, P) in enumerate((("tissage", 1.5), ("tissage", 2.0), ("tissage", 2.0), ("grain", 2.0))))
    face, penche, autre = (tirer(i, "tissage", P, TIRAGES_ECART, d) for i, P, d in ((4, 2.0, (0, 15)), (5, 2.0, (50, 60)), (6, 1.5, (0, 15))))
    return {k: (auc(t15[k], t20[k]), auc(t20b[k], g20[k]), ecart(face[k], penche[k]), ecart(face[k], autre[k])) for k in face}


def main():
    taches = [(sys.argv[1], cas, g) for cas, g in product(CAS, GRAINES)]
    with ProcessPoolExecutor(4) as ex:
        sorties = list(ex.map(mesurer, taches))
    print("moyenne (min à max) sur", len(GRAINES), "graines")
    print(f"{'':26}{'AUC 1,5 contre 2,0 mm':>26}{'AUC tissage contre grain':>28}{'écart, même tissu penché':>28}{'écart, autre tissage':>26}")
    for i, (pas, pente, bruit) in enumerate(CAS):
        print(f"\n{pas} mm par pixel, pente {pente}, bruit {bruit}")
        for k in sorties[0]:
            v = np.array([sorties[i * len(GRAINES) + j][k] for j in range(len(GRAINES))])
            print(f"{k:26}" + "".join(f"{f'{m:.2f} ({a:.2f} à {b:.2f})':>27}" for m, a, b in zip(v.mean(0), v.min(0), v.max(0))))


if __name__ == "__main__":
    main()
