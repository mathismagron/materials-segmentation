"""Contrôle les scènes préparées du second verdict, sans rendu, avec le code du premier (`verdict/controler.py`).

Lancer depuis `banc-synthese/`, après `fabriquer_verdict2.py preparer` :
    uv run --with manifold3d python ../methode-affinite-contexte/verdict2/controler_verdict2.py [scenes]
Écrit `apercus/<scene>.png` et `apercus/controles.json` dans MATERIALS_SEG_DATA/verdict2-affinite/. Ces aperçus montrent
la vérité : une méthode ne doit jamais les lire. La sortie du terminal ne donne que réussi ou manqué par contrôle.

Règles, fixées avant le tirage final :
- l'objet est entier dans le cadre aux 8 poses, sans face plate
- chaque matière couvre au moins 1,5 % des pixels de l'objet à la pose 0
- chaque paire de matières respecte un des critères de `scenes_verdict2`
- deux matières se distinguent dans l'image pour un observateur idéal. Sur les 8 poses, un pixel sur dix au moins
  s'écarte de l'autre matière de `ECART_MIN` écarts types du bruit de capteur, et de `ECART_MIN_MEILLEUR` dans un des
  deux sens
"""

import argparse
import json
import os
import sys

import fabriquer_verdict2 as fab  # pose les chemins, à importer en premier

import controler as premier

os.environ["MATSEG_BANC"] = fab.BANC

from banc.commun import synthetique
from scenes_verdict2 import ECART_PROCHE

PART_POSE_0 = 0.015
ECART_MIN, ECART_MIN_MEILLEUR = 5.0, 15.0

premier.ECART_RUGOSITE = ECART_PROCHE[0]


def verdicts(b):
    """Un verdict par règle, sans dire quelle matière est en cause."""
    ecarts, paires = {tuple(c.split(" pris pour ")): x["8 poses"] for c, x in b["ecart_bruit"].items()}, []
    for (m, autre), x in ecarts.items():
        y = ecarts.get((autre, m))
        paires.append(bool(x and y) and min(x[1], y[1]) >= ECART_MIN and max(x[1], y[1]) >= ECART_MIN_MEILLEUR)
    return {
        "objet_entier": b["objet_entier"],
        "faces_plates": b["faces_plates"] == 0,
        "part_pose_0": min(b["part_visible"]["0"]) >= PART_POSE_0,
        "paires": not b["paires_trop_proches"],
        "ecart_bruit": all(paires),
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenes", nargs="*", help="par défaut les huit")
    ap.add_argument("--detail", action="store_true", help="montre aussi les chiffres, donc les matières")
    a = ap.parse_args()
    dossier = synthetique() / "apercus"
    dossier.mkdir(exist_ok=True)
    fichier = dossier / "controles.json"
    bilans = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {}
    for nom in a.scenes or list(fab.SCENES_VERDICT2):
        b = premier.controler(nom, dossier)
        b["verdicts"] = verdicts(b)
        bilans[nom] = b
        print(nom, *(f"{c} : {'réussi' if x else 'MANQUÉ'}" for c, x in b["verdicts"].items()), sep="  ", flush=True)
        if a.detail:
            print(json.dumps({c: x for c, x in b.items() if c not in ("piege", "notes")}, indent=1, ensure_ascii=False))
    fichier.write_text(json.dumps(bilans, indent=1, ensure_ascii=False), encoding="utf-8")
