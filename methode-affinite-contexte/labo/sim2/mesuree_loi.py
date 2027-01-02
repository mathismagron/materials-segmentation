"""Loi « mesurée » (E260) : la force du relief et son effacement par la couleur, calés sur les 84 vraies matières d'UBO2014. Elle s'ajoute à n'importe quelle loi de l'usine, après coup, sans toucher à son hasard.

`caler(desc, graine)` donne à chaque matière à relief :
- `ampA`, le facteur qui amène sa pente visible à 0,27 mm à une valeur tirée dans la loi de sa classe. Nos tissus avaient une trame 1,7 fois trop forte, nos cuirs étaient trop lisses
- `rebond`, le `f` de la loi contraste = K (1 - f albédo) : la lumière que les flancs se renvoient efface l'ombrage d'une matière claire. Nos rendus valaient f = 0
"""

import math
import random

# substance des tuiles : (pente médiane vue à 0,27 mm, écart-type du logarithme, f moyen). Médianes et quarts mesurés par `labo.jumeaux.rebonds`. Les lignes « supposé » n'ont pas de mesure
CLASSES = {
    "tissu": (0.36, 0.45, 0.70), "duveteux": (0.27, 0.25, 0.35), "cuir": (0.33, 0.35, 0.70), "bois": (0.07, 0.30, 0.46), "pierre": (0.14, 0.45, 0.34), "papier": (0.18, 0.25, 0.58),
    "ceramique": (None, 0, 0.34),  # supposé : f de la pierre
    "mousse": (None, 0, 0.55), "caoutchouc": (None, 0, 0.45), "plastique": (None, 0, 0.45),  # supposé : force gardée, effacement entre pierre et tissu
}
BORNES = (0.12, 6.0)


def caler(desc, graine):
    """Rend une copie de la description, avec `ampA` et `rebond` par matière. Sans effet sur les métaux, le verre et les matières mesurées, qui portent déjà leurs rebonds."""
    from labo.sim2.banque import Fiches

    d, alea = dict(desc), random.Random(f"mesuree {graine}")
    d["mats"] = [dict(m) for m in desc["mats"]]
    for m in d["mats"]:
        tirage = alea.gauss(0, 1), alea.gauss(0, 0.12)  # tirés pour toutes : une matière de plus ne change pas les suivantes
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
    d["loi_mesuree"] = True
    return d
