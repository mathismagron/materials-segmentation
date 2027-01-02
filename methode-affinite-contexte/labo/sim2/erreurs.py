"""Les erreurs d'une vraie prise de vue, et le reflet qui varie lentement dans une matière (E279). Éteint sans `--erreurs`.

Ce que l'usine ne simulait pas, ou dix fois trop peu, d'après l'écart photo et copie (E277, E278) et l'audit du code :
- un gain par lampe ET par pose : elle n'avait qu'un gain par lampe, le même partout. Mesuré : 0,03 à 0,10 en logarithme, et quelques couples franchement faux
- une erreur d'éclairement lente le long de la surface. Mesuré : 0,025 (`plate`) à 0,15, matière comprise. Simulé jusqu'ici : 0,005 à 0,017
- un décalage commun à toutes les lampes, comme celui des flashs de Bonn (80 mm), et pas seulement un tremblement propre à chacune
- les normales du maillage déformé : avec le grain du scan, l'extraction recevait celles du vrai maillage
- un reflet qui varie lentement dans une matière mate : `etats.lent` s'y arrête à 0,045 sur ln(rugosité)

L'image est tracée avec les vraies valeurs, l'extraction reçoit les fausses. Rien n'est tiré dans le hasard de l'usine : mêmes scènes, mêmes matières.
"""

import math

import numpy as np
import torch

ONDES = 8


def _log(h, a, b):
    return float(math.exp(h.uniform(math.log(a), math.log(b))))


def tirer(h, V, L, distance, rayon):
    """Défauts d'une prise de vue, au format JSON. `distance` : des lampes à l'objet, `rayon` : de l'objet, en mm."""
    e = {"graine": int(h.integers(2**31)), "gain_pose": _log(h, 0.01, 0.10) if h.random() < 0.8 else 0.0, "ombrage": _log(h, 0.01, 0.12) if h.random() < 0.8 else 0.0, "ombrage_mm": _log(h, 0.15, 1.0) * rayon}
    if h.random() < 0.3:  # quelques photos franchement fausses : lampe cachée, flash mal étalonné
        n = max(1, int(round(h.uniform(0.005, 0.03) * V * L)))
        e["fausses"] = [[int(h.integers(V)), int(h.integers(L)), round(float(h.uniform(-0.9, -0.2)), 3)] for _ in range(n)]
    if h.random() < 0.3:
        u = h.normal(size=3)
        e["commun_mm"] = (u / np.linalg.norm(u) * h.uniform(0.005, 0.06) * distance).round(2).tolist()
    return e


def abimer_prise(desc, graine):
    """La description où la prise de vue porte ces erreurs."""
    d, h = dict(desc), np.random.default_rng([279, graine])
    distance = float(np.median(np.linalg.norm(np.asarray(d["C"]), axis=1)))
    d["prise"] = {**(d.get("prise") or {}), "erreurs": tirer(h, len(d["C"]), len(d["I0"]), distance, d["cote"] / 2.06 * d["pas"])}
    return d


def varier(desc, geo, graine):
    """Rugosité et force du reflet qui glissent lentement dans chaque matière non métallique. Une matière mesurée porte déjà les siennes."""
    from labo.sim2.usine import bruit

    geo = {**geo, **{k: np.array(geo[k], np.float32) for k in ("r1", "r2", "f0")}}
    P, coin = np.asarray(geo["v"])[np.asarray(geo["f"])].reshape(-1, 3), np.repeat(np.asarray(geo["e"]), 3)
    vus = []
    for i, m in enumerate(desc["mats"]):
        h, ici = np.random.default_rng([2790, graine, i]), coin == i
        if m.get("metal") or m.get("verre") or "mesuree" in m or m.get("sorte") == "trou" or not ici.any():
            vus.append(None)
            continue
        sr, sf = _log(h, 0.04, 0.30), _log(h, 0.04, 0.60)  # un champ de 3 mm, 0,25 sur ln(rugosité) et 0,6 sur ln(F0), rend la dispersion mesurée sur `minotaur` (E278)
        x, y = (np.clip(bruit(h, float(_log(h, 2.5, 50)), 2)(P[ici]), -2.2, 2.2) for _ in range(2))
        k = np.exp(sr * (x - x.mean()))
        geo["r1"][ici], geo["r2"][ici] = np.clip(geo["r1"][ici] * k, 0.03, 1), np.clip(geo["r2"][ici] * k, 0.03, 1)
        f = np.exp(sf * (y - y.mean())).astype(np.float32)
        geo["f0"][ici] = np.clip(geo["f0"][ici] * (f[:, None] if geo["f0"].ndim == 2 else f), 0.005, 0.95)
        vus.append([round(sr, 3), round(sf, 3)])
    return geo, vus


def abimer(desc, geo, graine):
    """Scène de l'usine -> la même, avec erreurs de prise de vue et reflets qui varient."""
    d = abimer_prise(desc, graine)
    geo, d["loi_erreurs"] = varier(d, geo, graine)
    return d, geo


class Champ:
    """Erreur en logarithme de chaque mesure : gain de la pose et de la lampe, plus une onde lente sur la surface, propre à chaque photo."""

    def __init__(self, e, V, L, appareil):
        h = np.random.default_rng([2791, e["graine"]])
        t = lambda x: torch.as_tensor(np.asarray(x), dtype=torch.float32, device=appareil)
        g = e["gain_pose"] * h.normal(size=(V, L))
        for v, l, x in e.get("fausses", ()):
            g[v, l] += x
        self.gain, self.force = t(g), e["ombrage"]
        k = h.normal(size=(ONDES, 3))
        self.k = t(k / np.linalg.norm(k, axis=1, keepdims=True) * 2 * math.pi / e["ombrage_mm"] / np.exp(h.uniform(0, 1, (ONDES, 1))))
        a = h.normal(size=(V, L, ONDES, 2))  # une somme de cosinus et de sinus de mêmes ondes : lente, et différente d'une photo à l'autre
        self.a = t(a / math.sqrt(ONDES))

    def __call__(self, P, vue):
        """`P` [n, 3] en mm, `vue` [n] numéro de la pose dans la scène. Rend [n, L]."""
        w = P @ self.k.T
        s = torch.zeros(len(P), self.gain.shape[1], device=P.device)
        if self.force:
            for v in vue.unique().tolist():
                i = vue == v
                s[i] = self.force * (torch.cos(w[i]) @ self.a[v, :, :, 0].T + torch.sin(w[i]) @ self.a[v, :, :, 1].T)
        return s + self.gain[vue]
