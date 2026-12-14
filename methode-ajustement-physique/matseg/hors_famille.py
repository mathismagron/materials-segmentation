"""E015 : simulateur de contrôle hors de la famille du modèle ajusté.

Les scènes d'E010 à E012 sont simulées avec le lobe GGX, le masquage de Smith et le diffus que l'ajustement contient.
Ici, rien de ce qui est simulé n'est dans le modèle ajusté :

- lobe de Beckmann (queue courte, alors que GGX a une queue longue), masquage en V de Cook et Torrance
- Fresnel de Schlick : le reflet monte aux angles rasants, le modèle ajusté a une force de reflet constante
- diffus des diélectriques qui baisse aux angles rasants, pour la lumière comme pour la vue, ce que ni Lambert ni
  Oren-Nayar ne font. La baisse est calée sur la boule vernie réelle de MARTINE : 18 % à n·l = 0,2, 9 % à 0,3 (E015).
  Variante sévère : le diffus d'Ashikhmin et Shirley, qui perd 59 % à n·l = 0,2, plus que tout objet réel mesuré
- erreurs de normales corrélées dans l'espace (un champ lisse plus un bruit par point), et non indépendantes
- ombres portées manquées : 1 % des mesures dites valides sont en réalité dans l'ombre. Sur le réel, 0,15 % (`rock`)
  à 1,8 % (`lego`) des mesures valides tombent sous 0,3 fois la prédiction mate (E015)

Ce contrôle ne sert à aucun réglage. Il reste une simulation par point : pas d'inter-réflexions, pas de pixel, pas de
saturation. Un rendu Blender reste nécessaire pour ces défauts-là.
"""

import numpy as np

from matseg import ajustement as aj
from matseg.etape_b import BRUIT_NOIR, COULEURS
from matseg.mesures import normer

DEFAUTS = {
    "normale_deg": 5.0,
    "part_lisse": 0.8,
    "gain": 0.03,
    "bruit": 0.02,
    "ombres_manquees": 0.01,
    "beckmann": True,
    "fresnel": True,
    "chute_rasante": 0.55,
    "diffus_as": False,
}
SEVERE = {**DEFAUTS, "diffus_as": True}


def champ_lisse(points, rng, n_ondes=4):
    """Champ vectoriel lisse sur l'objet, d'écart-type 1 par composante : quelques ondes de longueur proche de sa taille."""
    taille = np.ptp(points, axis=0).max()
    champ = np.zeros((len(points), 3))
    for _ in range(n_ondes):
        k = normer(rng.standard_normal(3)) * 2 * np.pi / (taille * rng.uniform(0.25, 0.6))
        champ += np.sqrt(2 / n_ondes) * np.cos(points @ k + rng.uniform(0, 2 * np.pi))[:, None] * rng.standard_normal(3)
    return champ


def beckmann(nl, nv, nh, vh, alpha):
    """Reflet de Beckmann multiplié par n·l, sans Fresnel : D G / (4 n·v), masquage en V. Nul si la LED est derrière."""
    c2 = np.clip(nh, 1e-4, 1) ** 2
    D = np.exp(-(1 - c2) / (c2 * alpha**2)) / (np.pi * alpha**2 * c2**2)
    G = np.minimum(1, 2 * nh * np.minimum(nv, np.clip(nl, 0, None)) / np.clip(vh, 1e-3, None))
    return np.where(nl > 0, D * G / (4 * nv), 0.0)


def simuler(d, points, mats, materiau, couleur, rng, defauts=DEFAUTS, detail=None, *, palette=COULEURS, rng_bruit=None):
    """Valeurs en réflectance absolue. `mats` : (rugosité de Beckmann, F0 par canal, métal). `points` : ceux de `d`.

    Seuls le bruit proportionnel et le noir utilisent `rng_bruit`. Par défaut on poursuit le tirage de `rng`
    pour reproduire E015 et E032 à l'identique.
    """
    bruit_n = defauts["part_lisse"] * champ_lisse(points, rng) + np.sqrt(1 - defauts["part_lisse"] ** 2) * rng.standard_normal(points.shape)
    n = normer(d["n0"] + np.tan(np.radians(defauts["normale_deg"])) / 1.177 * bruit_n)
    if detail is not None:
        detail["n"] = n
    nl, nv, nh = aj.angles(d, n)
    vh = np.sqrt(np.clip((1 + d["lv"]) / 2, 0, 1))
    schlick = (1 - vh) ** 5 if defauts["fresnel"] else np.zeros_like(vh)
    m = np.zeros((*nl.shape, 3), np.float32)
    par_obs = materiau[d["i"]]
    for j, (alpha, f0, metal) in enumerate(mats):
        z = par_obs == j
        f0 = np.asarray(f0, float)
        fresnel = f0 + (1 - f0) * schlick[z][..., None]
        lobe = beckmann(nl[z], nv[z], nh[z], vh[z], alpha) if defauts["beckmann"] else aj.ggx(nl[z], nv[z], nh[z], alpha)
        valeur = fresnel * lobe[..., None]
        if not metal:
            c = np.clip(nl[z], 0, 1)
            k = defauts["chute_rasante"]
            diffus = c / np.pi * (1 - k * (1 - c) ** 5) * (1 - k * (1 - nv[z]) ** 5)
            if defauts["diffus_as"]:
                diffus = 28 / (23 * np.pi) * c * (1 - (1 - c / 2) ** 5) * (1 - (1 - nv[z] / 2) ** 5) * (1 - f0.mean())
            valeur = valeur + palette[couleur[d["i"][z]]][:, None, :] * diffus[..., None]
        m[z] = valeur
    m = m * (1 + defauts["gain"] * rng.standard_normal(nl.shape[1]))[None, :, None]
    m = m * np.where(rng.random(nl.shape) < defauts["ombres_manquees"], 0.2, 1.0)[..., None]
    if rng_bruit is None:
        rng_bruit = rng
    m = m * (1 + defauts["bruit"] * rng_bruit.standard_normal(m.shape, dtype=np.float32))
    return (m + BRUIT_NOIR * rng_bruit.standard_normal(m.shape, dtype=np.float32)).astype(np.float32)
