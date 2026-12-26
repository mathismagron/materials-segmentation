"""Fabrique les 8 scènes du second verdict gelé : préparer (avant le rendu), finaliser (après), sceller, vérifier.

Lancer depuis `banc-synthese/`, avec MATERIALS_SEG_DATA posée :
    uv run --with manifold3d python ../methode-affinite-contexte/verdict2/fabriquer_verdict2.py preparer [scenes]
    uv run --with manifold3d python ../methode-affinite-contexte/verdict2/fabriquer_verdict2.py finaliser [scenes]
    uv run --with manifold3d python ../methode-affinite-contexte/verdict2/fabriquer_verdict2.py sceller
    uv run --with manifold3d python ../methode-affinite-contexte/verdict2/fabriquer_verdict2.py verifier
Sans nom de scène, les huit sont traitées. Les données vont dans MATERIALS_SEG_DATA/verdict2-affinite/. Le code du banc
et celui du premier verdict sont appelés tels quels. Le rendu, entre `preparer` et `finaliser`, est dans
`rendre_local.sh`.
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI), str(ICI.parent / "verdict")]

import fabriquer as premier  # code du premier verdict : poses, préparation, empreinte d'un fichier

# Une mise au point (graine d'essai) ne touche jamais au dossier du lot.
BANC = "verdict2-affinite" + ("/essai" if os.environ.get("VERDICT2_ESSAI") else "")
os.environ["MATSEG_BANC"] = BANC

from banc.commun import N_LED, bruit_tier, synthetique
from banc.finaliser import finaliser, image_rendue
from banc.verifier import cameras_et_verite, somme, verite_pose
from scenes_verdict2 import SCENES_VERDICT2

POSES = premier.POSES
EMPREINTES = ICI / "empreintes.json"
PROCESSUS = 4

premier.preparation.SCENES.update(SCENES_VERDICT2)


def bruit_de_rendu(nom, k):
    """Bruit de rendu sur bruit de capteur, par pixel de l'objet, LED et canal : médiane, 90e et 99e centiles. La mise
    au format retire le bruit de rendu du bruit de capteur ajouté : un rapport sous 1 ne laisse aucun excès."""
    verite = synthetique() / nom / "verite"
    bruit = bruit_tier(
        json.loads((synthetique() / "sources" / "reglages_martine.json").read_text(encoding="utf-8")), "d8"
    )
    d = verite / "brut" / f"pose_{k:02d}"
    objet = verite_pose(verite / "brut", k)["objet"] > 0.5
    rapports = []
    for j in range(N_LED):
        propre, variance = image_rendue(d, d / "b", j)
        capteur = np.array(bruit["a"]) + np.array(bruit["b"]) * propre[objet]
        rapports.append(np.sqrt(np.maximum(variance[objet], 0) / capteur))  # le filtre rend des zéros à -1e-21
    r = np.concatenate(rapports)
    return {
        "q50": float(np.median(r)),
        "q90": float(np.percentile(r, 90)),
        "q99": float(np.percentile(r, 99)),
        "part_au_dessus_de_1": float((r > 1).mean()),
    }


def mettre_au_format(scenes):
    for nom in scenes:
        brut = synthetique() / nom / "verite" / "brut"
        manquantes = [k for k in POSES if not (brut / f"pose_{k:02d}" / "b" / "fait").exists()]
        if manquantes:
            print(f"{nom} : poses non rendues {manquantes}, scène sautée")
            continue
        finaliser(nom, processus=PROCESSUS, poses=POSES)
        rendu = json.loads((brut / f"pose_{POSES[0]:02d}" / "fait").read_text(encoding="utf-8"))
        durees = [json.loads(f.read_text(encoding="utf-8"))["duree_s"] for f in brut.glob("pose_*/**/fait")]
        controles = {
            "echantillons_max_par_led": 2 * rendu["echantillons"],
            "duree_rendu_s": round(sum(durees), 1),
            "somme": somme(nom, brut, POSES),
            "cameras_et_verite": cameras_et_verite(nom, brut, POSES),
            "bruit_de_rendu": {str(k): bruit_de_rendu(nom, k) for k in POSES},
        }
        sortie = brut.parent / "controles.json"
        sortie.write_text(json.dumps(controles, indent=1, ensure_ascii=False), encoding="utf-8")
        print(nom, json.dumps(controles, ensure_ascii=False), flush=True)
        if controles["somme"]["ok"] and controles["cameras_et_verite"]["ok"]:
            shutil.rmtree(brut)
        else:
            print(f"{nom} : contrôle manqué, rendu brut gardé dans {brut}")


def attendus():
    return [
        f"{nom}/verite/{f}"
        for nom in SCENES_VERDICT2
        for f in ("geometrie.npz", *(f"pose_{k:02d}/materiau.png" for k in POSES))
    ]


def sceller():
    """Écrit toutes les empreintes, une seule fois. Refuse si une carte manque ou si le lot est déjà scellé."""
    if EMPREINTES.exists():
        raise SystemExit(f"lot déjà scellé : {EMPREINTES}")
    manquants = [c for c in attendus() if not (synthetique() / c).exists()]
    if manquants:
        raise SystemExit("fichiers manquants : " + ", ".join(manquants))
    contenu = {
        "dossier": f"MATERIALS_SEG_DATA/{BANC}",
        "poses": POSES,
        "sha256": {c: premier.empreinte(synthetique() / c) for c in attendus()},
    }
    EMPREINTES.write_text(json.dumps(contenu, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(contenu['sha256'])} empreintes écrites dans {EMPREINTES}")


def verifier():
    scelles = json.loads(EMPREINTES.read_text(encoding="utf-8"))["sha256"]
    changes = [
        c for c, e in scelles.items() if not (synthetique() / c).exists() or premier.empreinte(synthetique() / c) != e
    ]
    if changes:
        raise SystemExit("fichiers scellés qui ont changé ou disparu : " + ", ".join(changes))
    print(f"{len(scelles)} empreintes sur {len(scelles)} conformes")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("etape", choices=["preparer", "finaliser", "sceller", "verifier"])
    ap.add_argument("scenes", nargs="*", help="par défaut les huit")
    a = ap.parse_args()
    inconnues = set(a.scenes) - set(SCENES_VERDICT2)
    if inconnues:
        ap.error(f"scènes inconnues : {sorted(inconnues)}")
    choisies = a.scenes or list(SCENES_VERDICT2)
    if a.etape == "preparer":
        premier.preparer(choisies)
    elif a.etape == "finaliser":
        mettre_au_format(choisies)
    elif a.etape == "sceller":
        sceller()
    else:
        verifier()
