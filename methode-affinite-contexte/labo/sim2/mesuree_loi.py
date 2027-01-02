"""Loi « mesurée » (E260) : la force du relief et son effacement par la couleur, calés sur les 84 vraies matières d'UBO2014. Elle s'ajoute à n'importe quelle loi de l'usine, après coup, sans toucher à son hasard.

`caler(desc, graine)` donne à chaque matière à relief :
- `ampA`, le facteur qui amène sa pente visible à 0,27 mm à une valeur tirée dans la loi de sa classe. Nos tissus avaient une trame 1,7 fois trop forte, nos cuirs étaient trop lisses
- `rebond`, le `f` de la loi contraste = K (1 - f albédo) : la lumière que les flancs se renvoient efface l'ombrage d'une matière claire. Nos rendus valaient f = 0
- `reflets` (E263) : les deux lobes, F0, la rugosité du diffus et le duvet d'une vraie matière de la même classe, tirée au sort parmi celles ajustées par `labo.jumeaux.ajuster`. Nos plages inventées donnaient des
  reflets deux à huit fois trop faibles et trop étroits entre 10 et 40 degrés du miroir
"""

import json
import math
import random
from functools import lru_cache
from pathlib import Path

import numpy as np

# substance des tuiles : (pente médiane vue à 0,27 mm, écart-type du logarithme, f). Reflet, relief et effacement ajustés ensemble par `labo.jumeaux.ajuster` : lus à part, le reflet blanc d'un cuir passait pour un effacement
CLASSES = {
    "tissu": (0.20, 0.50, 0.50), "duveteux": (0.21, 0.20, 0.0), "cuir": (0.13, 0.25, 0.05), "bois": (0.044, 0.20, 0.10), "pierre": (0.10, 0.60, 0.35), "papier": (0.155, 0.20, 0.50),
    "ceramique": (None, 0, 0.05), "mousse": (None, 0, 0.30), "caoutchouc": (None, 0, 0.10), "plastique": (None, 0, 0.10),  # supposé, sans mesure : la force de la tuile est gardée
}
BORNES = (0.12, 6.0)
# classe de nos tuiles -> classes mesurées où tirer le reflet
REFLETS = {"tissu": ("fabric", "fabric", "merl-tissu", "carpet"), "duveteux": ("felt", "felt", "carpet"), "cuir": ("leather",), "bois": ("wood", "merl-bois"), "pierre": ("stone", "stone", "merl-pierre"), "papier": ("wallpaper",),
           "plastique": ("merl-plastique", "merl-plastique", "merl-peinture"), "caoutchouc": ("merl-caoutchouc",), "mousse": ("merl-mousse", "merl-caoutchouc"), "ceramique": ("merl-plastique",)}
GARDENT_LEUR_POLI = {"plastique", "ceramique", "mousse", "caoutchouc"}  # leur rugosité dit leur finition (brillant, satiné, mat) : on prend la mesure la plus proche, pas une au hasard
SANS_REFLET = {"daim", "nubuck", "satin", "cuir_verni", "suede"}  # leur duvet ou leur lustre est leur signature, et UBO2014 n'en a pas


@lru_cache(1)
def mesurees():
    T = {}
    for x in json.loads(Path(__file__).with_name("matieres_mesurees.json").read_text(encoding="utf-8")).values():
        if x["erreur"] < 0.25:
            T.setdefault(x["classe"], []).append(x)
    return T


def reflet(alea, classe, poli=None):
    """Le reflet d'une vraie matière de cette classe, à peine bousculé. `poli` : rugosité d'origine, à respecter pour les matières dont elle dit la finition."""
    if classe not in REFLETS:
        return None
    L = mesurees()[alea.choice(REFLETS[classe])]
    if classe in GARDENT_LEUR_POLI and poli:
        L = sorted(L, key=lambda x: abs(math.log(x["r1"] / poli)))[:4]
    x = alea.choice(L)
    b = lambda s: math.exp(alea.gauss(0, s))
    return {"r": min(1.0, x["r1"] * b(0.08)), "ratio2": max(1.0, x["ratio2"] * b(0.05)), "w2": min(0.95, x["w2"] * b(0.1)), "f0": min(0.9, x["f0"] * b(0.1)), "sigma": min(1.0, x["sigma"] * b(0.1)), "sheen": min(1.0, x["sheen"] * b(0.1)),
            "sheen_r": min(1.0, x["sheen_r"])}


def caler(desc, graine, geo=None, reflets=True):
    """Rend une copie de la description, avec `ampA`, `rebond` et le reflet mesuré de chaque matière. Avec `geo` : rend aussi les tableaux, dont la rugosité et F0 suivent, état et usure compris. Sans effet sur les métaux, le verre et les matières mesurées, qui portent déjà leurs rebonds."""
    from labo.sim2.banque import Fiches

    d, alea = dict(desc), random.Random(f"mesuree {graine}")
    d["mats"] = [dict(m) for m in desc["mats"]]
    if geo is not None:
        geo = dict(geo)
        coin = np.repeat(np.asarray(geo["e"]), 3)
        for c in ("r1", "r2", "f0"):
            geo[c] = np.array(geo[c], np.float32)
    vrai = list(range(len(d["mats"])))  # deux fiches d'une même matière vraie (autre grain, nervures) gardent le même reflet et le même effacement
    if geo is not None and "e_vrai" in geo:
        e, w = np.asarray(geo["e"]), np.asarray(geo["e_vrai"])
        vrai = [int(w[np.argmax(e == i)]) if (e == i).any() else i for i in vrai]
    tirages = {}
    for i, m in enumerate(d["mats"]):
        tirage = tirages.setdefault(vrai[i], (random.Random(f"relief {graine} {vrai[i]}").gauss(0, 1), random.Random(f"rebond {graine} {vrai[i]}").gauss(0, 0.12)))
        a_part = random.Random(f"reflet {graine} {vrai[i]}")
        if m.get("metal") or m.get("verre") or "mesuree" in m or m.get("sorte") == "trou":
            continue
        classe = m.get("substance") or m.get("sur")
        if classe == "tissu" and (m.get("sorte") in ("tissu_duveteux",) or m.get("nom") in ("velours", "feutre", "polaire", "fourrure_doublure")):
            classe = "duveteux"
        if classe not in CLASSES:
            continue
        pente, sigma, f = CLASSES[classe]
        m["rebond"] = min(0.95, max(0.0, f + tirage[1]))
        if pente and m.get("tuileA"):
            vue = Fiches.lire(tuple(m["tuileA"]), "vue", 0.27)
            if vue > 0.01:
                m["ampA"] = min(BORNES[1], max(BORNES[0], pente * math.exp(sigma * tirage[0]) / vue))
        if reflets and not {m.get("sorte"), m.get("nom")} & SANS_REFLET and (x := reflet(a_part, classe, m.get("r_ref"))) and not m.get("vernis", 0) > 0.5:
            m |= {"w2": x["w2"], "sigma": x["sigma"], "sheen": x["sheen"], "sheen_r": x["sheen_r"], "reflet_mesure": x}
            if geo is not None:
                ici = coin == i
                k = x["r"] / max(m["r_ref"], 1e-3)
                geo["r1"][ici] = np.clip(geo["r1"][ici] * k, 0.03, 1)
                geo["r2"][ici] = np.clip(geo["r1"][ici] * x["ratio2"], 0.03, 1)
                geo["f0"][ici] = np.clip(geo["f0"][ici] * x["f0"] / max(float(np.mean(m["f0_ref"])), 1e-3), 0.005, 0.95)
    if d.get("prise"):  # le bruit par couleur de MARTINE, plus ou moins marqué d'un appareil à l'autre
        k = alea.uniform(0, 1.2)
        d["prise"] = {**d["prise"], "bruit_couleur": [round(x**k, 3) for x in (1.93, 0.58, 0.89)]}
    d["loi_mesuree"] = True
    return d if geo is None else (d, geo)
