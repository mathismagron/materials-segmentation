"""Archives publiées sur le dépôt Hugging Face, et leur chemin dans le dépôt.

Chaque archive a des chemins relatifs au dossier du jeu (`<scene>/mvps/d8/...`), pour s'extraire telle quelle dans
`MATERIALS_SEG_DATA/<jeu>/`. Les rendus bruts du banc (`verite/brut/`) ne sont jamais publiés.
"""

import tarfile

from . import commun

# Le journal d'une relecture porte le nom du relecteur, ses horaires et ses commentaires : il reste local.
EXCLUS = {"brut", "__pycache__", "controle", "journal.jsonl", "coups", "atelier_ouvert.json", "verrou", "proposition.json"}
# Le reste d'une relecture se retrouve dans la vérité finale, sans les notes libres du relecteur (`cloture.sans_notes`).
RELECTURE = "_relu_"
DEFORMATION = "deformation.npz"  # décalages locaux entre photos et maillage (`recalage.deformer`)
# Jeux tenus à part du banc : leur dossier local est aussi leur dossier sur le dépôt.
BONN, OPENILLUMINATION = "bonn2011", "openillumination"
LOTS_A_PART = {"verdict-affinite", BONN, OPENILLUMINATION}
# Objets qui jugeront les méthodes une seule fois : leur vérité reste locale jusqu'à ce que la chaîne soit figée.
PREUVES = {(OPENILLUMINATION, "obj_16_friends_cup"), (OPENILLUMINATION, "obj_18_fabric_hat")}


def element_martine(jeu, objet):
    return jeu == "martine" and objet is None


def chemin_hub(jeu, objet, quoi):
    """`quoi` : une résolution (`d8`), `verite`, `calibration` (objet décrit par `objet.json`) ou `commun`. Pour une copie de MARTINE (`objet` absent), `quoi` est un
    élément de Dataverse (`rock/mvps/d8`, `rock/gt`, `calibration/lights`, `docs`), archivé tel quel."""
    prefixe = jeu if jeu == "martine" or jeu in LOTS_A_PART else "synthetic"
    if element_martine(jeu, objet):
        return f"martine/{quoi}.tar"
    if quoi == "commun":
        return f"{prefixe}/commun.tar"
    return f"{prefixe}/{objet}/{quoi}.tar"


def contenu(jeu, objet, quoi):
    """Dossiers à mettre dans l'archive, relatifs à `MATERIALS_SEG_DATA/<jeu>/`."""
    if element_martine(jeu, objet):
        return [quoi]
    if quoi == "commun":
        return ["calibration", "docs", "sources"]
    if quoi == "verite":
        return [f"{objet}/verite"]
    if quoi == "calibration":
        return [f"{objet}/objet.json", f"{objet}/masques", f"{objet}/{DEFORMATION}"]  # le dernier n'existe pas toujours
    return [f"{objet}/mvps/{quoi}", f"{objet}/gt"]


def fichiers(jeu, objet, quoi):
    base = commun.racine() / jeu
    exclus = EXCLUS | {"verite"} if element_martine(jeu, objet) else EXCLUS
    liste = []
    for dossier in contenu(jeu, objet, quoi):
        racine = base / dossier
        for chemin in [racine] if racine.is_file() else sorted(racine.rglob("*")):
            relatif = chemin.relative_to(base)
            if chemin.is_file() and not exclus & set(relatif.parts) and not any(RELECTURE in p for p in relatif.parts):
                liste.append(relatif)
    return liste


def empaqueter(jeu, objet, quoi, sortie):
    """Écrit l'archive dans `sortie` et rend son chemin. Erreur si elle serait vide, ou si c'est la vérité d'un objet de preuve."""
    if quoi == "verite" and (jeu, objet) in PREUVES:
        raise PermissionError(f"{objet} est un objet de preuve : sa vérité ne se publie pas")
    liste = fichiers(jeu, objet, quoi)
    if not liste:
        raise FileNotFoundError(f"rien à empaqueter pour {jeu}/{objet}/{quoi}")
    sortie.parent.mkdir(parents=True, exist_ok=True)
    base = commun.racine() / jeu
    with tarfile.open(sortie, "w", format=tarfile.PAX_FORMAT) as tar:
        for relatif in liste:
            tar.add(base / relatif, arcname=relatif.as_posix(), recursive=False)
    return sortie
