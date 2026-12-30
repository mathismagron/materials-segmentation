"""Modèles interdits à dev3, et contrôle automatique : aucun modèle du lot n'a déjà servi, ni n'est un objet interdit.

    python dev3/exclusions.py [--machine ~/s]     sort en erreur si un modèle de `modeles.json` est interdit

`--machine` ajoute les listes de modèles d'entraînement qui ne sont pas dans le dépôt (`chaussures*`, `glb`, `pieces`).
Seuls les identifiants de Sketchfab sont lus dans les fichiers, jamais les textes ni les notes.
"""

import argparse
import json
import re
from pathlib import Path

ICI = Path(__file__).resolve().parent
METHODE = ICI.parent
UID = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
DEPOT = [METHODE / "dev2/modeles.json", *sorted(METHODE.glob("verdict*")), METHODE / "labo/sim2", METHODE / "labo/trace",
         METHODE / "affinite_contexte", METHODE.parent / "banc-synthese", METHODE.parent / "docs"]
MACHINE = ("chaussures*/**/modeles.json", "chaussures_vraies/liste.json", "glb/modeles.json", "pieces/modeles.json")
# Objets interdits, dans le titre, les étiquettes et la description
OBJETS = re.compile(r"reebok|\bnano\b|moka|cafeti[eè]re|bialetti|coffee ?pot|espresso ?(pot|maker)|percolator|minotaur|buddha|bouddha|"
                    r"straw ?hat|chapeau de paille|fabric ?hat|bucket ?hat|\bplates?\b|assiette", re.I)


def uids(chemin):
    fichiers = [chemin] if chemin.is_file() else [f for f in chemin.rglob("*") if f.suffix in (".py", ".json", ".md")
                                                  and ".venv" not in f.parts]
    return set().union(*(UID.findall(f.read_text(encoding="utf-8", errors="ignore")) for f in fichiers)) if fichiers else set()


def interdits(machine=None):
    """Identifiants interdits, par source."""
    par = {str(d.relative_to(METHODE.parent)): uids(d) for d in DEPOT if d.exists()}
    if machine:
        for motif in MACHINE:
            fichiers = sorted(Path(machine).expanduser().glob(motif))
            if not fichiers:
                raise SystemExit(f"liste absente de la machine : {motif}")
            par[motif] = set().union(*(uids(f) for f in fichiers))
    return par


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--machine", type=Path)
    a = ap.parse_args()
    par, fautes = interdits(a.machine), []
    for source, s in par.items():
        print(f"{len(s):5d} identifiants dans {source}")
    modeles = json.loads((ICI / "modeles.json").read_text(encoding="utf-8"))["modeles"]
    for nom, m in modeles.items():
        fautes += [f"{nom} : {m['uid']} est dans {source}" for source, s in par.items() if m["uid"] in s]
        texte = " ".join([m["titre"], *m.get("etiquettes", []), m.get("description", "")]).replace("_", " ")
        if OBJETS.search(texte):
            fautes.append(f"{nom} : objet interdit, « {OBJETS.search(texte).group()} » dans sa fiche")
        if m["licence"] not in ("CC-BY-4.0", "CC0-1.0"):
            fautes.append(f"{nom} : licence {m['licence']}")
    if len({m["uid"] for m in modeles.values()}) != len(modeles):
        fautes.append("un modèle sert deux fois")
    print("\n".join(fautes) if fautes else f"{len(modeles)} modèles, aucun interdit parmi {len(set().union(*par.values()))} identifiants")
    raise SystemExit(bool(fautes))
