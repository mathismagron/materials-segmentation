"""Fabrique les 9 scènes du verdict gelé : préparer (avant le rendu), finaliser (après), sceller (empreintes).

Lancer depuis `banc-synthese/`, avec MATERIALS_SEG_DATA posée :
    uv run python ../methode-affinite-contexte/verdict/fabriquer.py preparer [scenes]
    uv run python ../methode-affinite-contexte/verdict/fabriquer.py finaliser [scenes]
    uv run python ../methode-affinite-contexte/verdict/fabriquer.py sceller
Sans nom de scène, les neuf sont traitées. Les données vont dans MATERIALS_SEG_DATA/verdict-affinite/. Le code du banc
est appelé tel quel, les scènes sont ajoutées à son dictionnaire en mémoire.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
os.environ["MATSEG_BANC"] = "verdict-affinite"
sys.path[:0] = [str(ICI), str(ICI.parents[1] / "banc-synthese")]

from banc import preparer as preparation
from banc.commun import racine, sources, synthetique
from banc.finaliser import finaliser
from scenes_verdict import SCENES_VERDICT

POSES = [0, 8, 10, 13, 24, 73, 77, 83]
EMPREINTES = ICI / "empreintes.json"

preparation.SCENES.update(SCENES_VERDICT)


def preparer(scenes):
    if not (sources() / "reglages_martine.json").exists():
        shutil.copytree(racine() / "synthetic" / "sources", sources(), dirs_exist_ok=True)
    for nom in scenes:
        if (synthetique() / nom / "mvps").exists():
            raise SystemExit(f"{nom} est déjà rendue et finalisée : la préparer à nouveau fausserait sa vérité")
        preparation.preparer(nom, 0, 1)


def mettre_au_format(scenes):
    for nom in scenes:
        if not (synthetique() / nom / "verite" / "brut").exists():
            print(f"{nom} : pas de rendu brut, scène sautée")
            continue
        finaliser(nom, supprimer_brut=True, processus=6, poses=POSES)


def empreinte(chemin):
    with open(chemin, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sceller():
    """Écrit les empreintes présentes. Refuse si un fichier déjà scellé a changé ou disparu."""
    attendus = [f"{nom}/verite/{f}" for nom in SCENES_VERDICT
                for f in ("geometrie.npz", *(f"pose_{k:02d}/materiau.png" for k in POSES))]
    presents = {c: empreinte(synthetique() / c) for c in attendus if (synthetique() / c).exists()}
    anciens = json.loads(EMPREINTES.read_text(encoding="utf-8"))["sha256"] if EMPREINTES.exists() else {}
    changes = [c for c, e in anciens.items() if presents.get(c) != e]
    if changes:
        raise SystemExit("fichiers déjà scellés qui ont changé ou disparu : " + ", ".join(changes))
    contenu = {"dossier": "MATERIALS_SEG_DATA/verdict-affinite", "poses": POSES, "sha256": presents}
    EMPREINTES.write_text(json.dumps(contenu, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(presents)} empreintes sur {len(attendus)} attendues, dans {EMPREINTES}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("etape", choices=["preparer", "finaliser", "sceller"])
    ap.add_argument("scenes", nargs="*", help="par défaut les neuf")
    a = ap.parse_args()
    inconnues = set(a.scenes) - set(SCENES_VERDICT)
    if inconnues:
        ap.error(f"scènes inconnues : {sorted(inconnues)}")
    choisies = a.scenes or list(SCENES_VERDICT)
    if a.etape == "preparer":
        preparer(choisies)
    elif a.etape == "finaliser":
        mettre_au_format(choisies)
    else:
        sceller()
