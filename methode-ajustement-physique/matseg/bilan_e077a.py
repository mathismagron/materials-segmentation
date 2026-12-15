"""Tableaux d'E077a à partir des sorties de `matseg.impression_s30`."""
import json
import sys
from collections import defaultdict
from pathlib import Path

SORTIE = Path("runs/E077a")
FACTEURS = ("periode", "pas", "dome", "courbure", "theta", "alpha", "contraste", "dephasage")


def charger(lot):
    return json.loads((SORTIE/f"{lot}.json").read_text(encoding="utf-8"))


def mesures(r):
    return sorted(k for k in r["cas"][0] if isinstance(r["cas"][0][k], dict))


RELIEF = {"lisse_unie": 0, "lisse_imprimee": 0, "relief_uni": 1, "relief_imprime": 1}


def juste(c, mesure):
    """Réussite de la segmentation. Sur une scène uniforme, on exige en plus que la classe
    unique soit la bonne (relief ou non), à 1 % des pixels près."""
    r = c[mesure]
    if c["scene"] in RELIEF:
        return r["reussi"] and abs(r["part_relief"] - RELIEF[c["scene"]]) <= .01
    return r["reussi"]


def reussites(cas, mesure, filtre=lambda c: True):
    par_scene = defaultdict(lambda: [0, 0])
    for c in cas:
        if filtre(c):
            par_scene[c["scene"]][0] += juste(c, mesure)
            par_scene[c["scene"]][1] += 1
    return par_scene


def tableau(lot, choix=None):
    r = charger(lot)
    noms = choix or mesures(r)
    scenes = list(dict.fromkeys(c["scene"] for c in r["cas"]))
    print(f"## {lot}\n")
    print("| Mesure | AUC | AUC imprimé contre relief | " + " | ".join(scenes) + " |")
    print("|---|---|---|" + "---|"*len(scenes))
    for m in noms:
        a = r["auc"][m]
        auc = " / ".join(f"{v['auc']:.3f}" for v in a.values())
        piege = " / ".join(f"{v['auc_imprime_contre_relief']:.3f}" for v in a.values())
        s = reussites(r["cas"], m)
        print(f"| {m} | {auc} | {piege} | " + " | ".join(f"{s[x][0]}/{s[x][1]}" for x in scenes) + " |")
    print()


def facteurs(lot, mesure, scene):
    r = charger(lot)
    print(f"### {lot}, {mesure}, {scene}\n")
    for f in FACTEURS:
        t = defaultdict(lambda: [0, 0])
        for c in r["cas"]:
            if c["scene"] == scene:
                t[c[f]][0] += juste(c, mesure)
                t[c[f]][1] += 1
        print(f"- {f} : " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in sorted(t.items(), key=lambda x: str(x[0]))))
    print()


if __name__ == "__main__":
    lot = sys.argv[1]
    tableau(lot)
    for m in sys.argv[2:]:
        for scene in ("piege", "relief_seul", "peinture_lisse", "peinture_relief"):
            facteurs(lot, m, scene)
