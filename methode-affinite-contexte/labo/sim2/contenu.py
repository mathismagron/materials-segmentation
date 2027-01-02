"""Loi « voisine » (E265) : des scènes aussi difficiles que les vrais objets. Posée après coup sur une scène de l'usine, avant `mesuree_loi.caler`, sans toucher à son hasard ni à sa forme.

`rapprocher(desc, geo, graine, force)` :
- étoffes : une trame de plus dans la scène ressemble le plus souvent à une trame déjà là (même échelle, même sens, même régularité, `signatures.voisines`), au lieu d'être tirée au hasard dans toute la banque
- matières lisses : leur poli se rapproche de celui d'une autre, sans descendre sous un écart visible
- toutes : la couleur varie à l'intérieur d'une même matière, finement et lentement, en clarté et en teinte. Nos matières étaient d'une couleur presque unie, et P9 les séparait pour cela (E258)
La vérité ne change pas : deux trames différentes restent deux matières, et une couleur qui varie n'en fait jamais deux.
"""

import math
import random

import numpy as np

# Écart-type de la couleur (en logarithme) dans une même matière, aux trois échelles du traceur (0,5 à 2, 2 à 10, 10 à 50 mm) : clarté, teinte, puis écart-type du logarithme d'une matière à l'autre.
# Calé sur `moka_pot`, `Shoe` et `minotaur` (`labo.jumeaux.variations`) : ce qui manque à une copie d'usine pour varier autant que la photo. Un même point y montre la même couleur d'une pose à l'autre (accord de 0,4 à 0,9)
VARIATION = {"tissu": ((0.06, 0.06, 0.07), (0.03, 0.03, 0.04), 0.8), "cuir": ((0.12, 0.13, 0.15), (0.05, 0.06, 0.07), 0.6), "metal": ((0.12, 0.15, 0.20), (0.06, 0.08, 0.10), 0.6), "pierre": ((0.20, 0.25, 0.25), (0.05, 0.07, 0.08), 0.6),
             "bois": ((0.15, 0.15, 0.15), (0.05, 0.06, 0.06), 0.6), None: ((0.05, 0.06, 0.08), (0.025, 0.03, 0.04), 0.8)}
ECART_POLI = 0.35  # écart minimal de logarithme de rugosité entre deux lisses que rien d'autre ne distingue


def rapprocher(desc, geo, graine, force=1.0):
    """Rend (description, tableaux). `force` : part des matières rapprochées, 0 à 1."""
    from labo.sim2.banque import Fiches
    from labo.sim2.signatures import voisines

    alea = random.Random(f"voisines {graine}")
    d, geo = dict(desc), dict(geo)
    d["mats"] = mats = [dict(m) for m in desc["mats"]]
    e = np.asarray(geo["e"])
    vrai = [int(np.asarray(geo["e_vrai"])[np.argmax(e == i)]) if "e_vrai" in geo and (e == i).any() else i for i in range(len(mats))]
    notes = []
    # 1. Les trames
    for classe in ("tissu", "cuir"):
        ancre, pris = None, set()
        for i, m in enumerate(mats):
            if m.get("substance") != classe or "mesuree" in m or not m.get("tuileA") or m["tuileA"][0] not in ("relief", "texture"):
                continue
            if classe == "cuir" and ancre is not None:
                continue  # deux grains de cuir sont souvent la même matière : on n'y touche pas
            if ancre is None or vrai[i] == ancre[2]:
                ancre = ancre or (tuple(m["tuileA"]), m["coteA"], vrai[i])
                pris.add(tuple(m["tuileA"])[:2])
                continue
            if alea.random() > 0.75 * force:
                continue
            L = [r for _, r in voisines(ancre[0], classe, 30) if r[:2] not in pris][:10]
            if not L:
                continue
            r = alea.choice(L)
            p0, p1 = (Fiches.lire(x, "periode") or 2.0 for x in (ancre[0], r))
            zoom0 = ancre[1] / Fiches.lire(ancre[0], "cote")
            m["tuileA"], m["coteA"] = list(r), Fiches.lire(r, "cote") * min(2.0, max(0.5, p0 * zoom0 / p1 * alea.uniform(0.8, 1.25)))
            pris.add(r[:2])
            notes.append(["trame", i])
    # 2. Le poli des lisses
    lisses = [i for i, m in enumerate(mats) if m.get("substance") in ("plastique", "caoutchouc", "mousse", "ceramique") and not m.get("metal") and not m.get("tuileA") and m.get("r_ref")]
    for k, i in enumerate(lisses[1:], 1):
        j = lisses[alea.randrange(k)]
        if vrai[i] == vrai[j] or alea.random() > 0.5 * force:
            continue
        a, b = math.log(mats[j]["r_ref"]), math.log(mats[i]["r_ref"])
        v = a + math.copysign(alea.uniform(ECART_POLI, 0.8), b - a or 1)
        if abs(v - a) >= abs(b - a) or not math.log(0.05) < v < 0:
            continue
        r = math.exp(v)
        ici = np.repeat(e == i, 3)
        for c in ("r1", "r2"):
            geo[c] = np.array(geo[c], np.float32)
            geo[c][ici] = np.clip(geo[c][ici] * r / mats[i]["r_ref"], 0.03, 1)
        mats[i]["r_ref"] = r
        notes.append(["poli", i])
    # 3. La couleur qui varie
    par = {}
    for i, m in enumerate(mats):
        if m.get("sorte") == "trou" or "mesuree" in m or m.get("verre"):
            continue
        if vrai[i] not in par:
            cl, te, s = VARIATION.get("metal" if m.get("metal") else m.get("substance"), VARIATION[None])
            k, t = math.exp(s * alea.gauss(0, 1)), alea.uniform(0, 2 * math.pi)
            par[vrai[i]] = {**{f"cl{j}": min(0.5, x * k * math.exp(alea.gauss(0, 0.3))) for j, x in enumerate(cl)}, **{f"te{j}": min(0.25, x * k * math.exp(alea.gauss(0, 0.3))) for j, x in enumerate(te)}, "ter": math.cos(t), "teb": math.sin(t),
                            "phase": alea.uniform(1, 50)}
        m |= par[vrai[i]]
    d["loi_voisine"] = notes
    return d, geo
