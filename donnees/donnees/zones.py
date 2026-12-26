"""Zones d'une annotation : ce qui est sûr, ce qui est incertain, les finitions, les variantes et les paires.

Une annotation découpe la surface en zones numérotées, une par face, dans `zone_faces.npy` (uint8, 0 = sans avis).
La légende `materiaux.json` dit ce que vaut chaque zone, sous la clé `zones` :

    {"id": 2, "nom": "nervures", "statut": "sur", "matiere": "aluminium", "finition": "polie", "raison": "..."}
    {"id": 5, "nom": "charniere", "statut": "incertain", "matiere": "aluminium", "reponses": ["aluminium", "acier"],
     "raison": "...", "vues": [{"pose": 25, "led": 2}]}

- `sur` : la zone est notée, avec sa matière. Une finition différente du même métal ne change pas la matière.
- `incertain` : la zone sort de la note. `matiere` n'est que l'hypothèse la plus probable, ou `null`.

`materiau_faces.npy` se déduit des zones et garde son format : le numéro de la matière, ou 255 hors de la note. Un
lecteur qui ne connaît que ce fichier, ou `materiau.png`, écarte donc les zones incertaines sans rien changer.

Une matière de la liste `materiaux` peut donner sa teinte à l'écran, proche de la vraie : `"couleur": [60, 200, 110]`.

Une variante admise est une autre lecture de l'objet, fixée avant toute note, qui vaut pour toutes les méthodes :

    {"nom": "finitions_separees", "description": "...", "fixee_le": "2026-12-26", "par_finition": true}
    {"nom": "bouton_a_part", "description": "...", "fixee_le": "2026-12-26", "zones": {"bouton": "plastique_du_bouton"}}

    {"nom": "plastiques_reunis", "fixee_le": "2026-12-26", "matieres": {"film": "plastique", "coque": "plastique"}}

La première donne son propre groupe à chaque finition d'une matière. La seconde nomme les zones qui changent de groupe. La
troisième renomme des matières, donc elle reste juste quand la relecture change la matière d'une zone. À préférer.

Les paires de points sont dans `paires.json`, avec le numéro de la zone de chaque point. Format et règles :
`docs/annotation.md`.
"""

import json

import numpy as np

from . import labels

STATUTS = ("sur", "incertain")
REPONSES_PAIRE = ("meme", "meme_finition_differente", "differente", "ne_sait_pas")
CONFIANCES = ("sure", "moyenne")
FINITIONS_SEPAREES = "finitions_separees"
HORS_NOTE = labels.NON_COUVERT


def verifier(legende):
    """Lève une erreur si la légende se contredit. Rend la légende."""
    noms = [m["nom"] for m in legende["materiaux"]]
    if len(set(noms)) != len(noms):
        raise ValueError("deux matières portent le même nom")
    for m in legende["materiaux"]:
        c = m.get("couleur")
        if c is not None and not (len(c) == 3 and all(isinstance(v, int) and 0 <= v <= 255 for v in c)):
            raise ValueError(f"matière {m['nom']} : `couleur` attend trois entiers de 0 à 255")
    zones = legende.get("zones", [])
    ids, noms_zones = [z["id"] for z in zones], [z["nom"] for z in zones]
    if len(set(ids)) != len(ids) or len(set(noms_zones)) != len(noms_zones):
        raise ValueError("deux zones portent le même numéro ou le même nom")
    for z in zones:
        if not 0 < z["id"] < HORS_NOTE:
            raise ValueError(f"numéro de zone impossible : {z['id']}")
        if z["statut"] not in STATUTS:
            raise ValueError(f"zone {z['nom']} : statut inconnu {z['statut']}")
        if z["statut"] == "sur" and z.get("matiere") not in noms:
            raise ValueError(f"zone sûre {z['nom']} : matière inconnue {z.get('matiere')}")
        if z["statut"] == "incertain" and not z.get("raison"):
            raise ValueError(f"zone incertaine {z['nom']} : il manque la raison du doute")
    for v in legende.get("variantes", []):
        inconnues = set(v.get("zones", {})) - set(noms_zones)
        if inconnues:
            raise ValueError(f"variante {v['nom']} : zones inconnues {sorted(inconnues)}")
        # Une matière peut n'exister que dans une réponse proposée : elle servira si le relecteur la choisit.
        possibles = {r["matiere"] if isinstance(r, dict) else r for z in zones for r in z.get("reponses") or []} | set(noms)
        inconnues = set(v.get("matieres", {})) - possibles
        if inconnues:
            raise ValueError(f"variante {v['nom']} : matières inconnues {sorted(inconnues)}")
    return legende


def table(legende, variante=None):
    """Étiquette de chaque numéro de zone (256 cases) et nom de chaque étiquette. 255 pour ce qui sort de la note.

    Sans `variante`, c'est la lecture principale. Une variante donne un autre groupe aux zones ou aux matières qu'elle cite.
    Les autres gardent la lecture principale, une zone incertaine non citée reste donc hors de la note.
    """
    noms = [m["nom"] for m in legende["materiaux"]]
    etiquettes = np.full(256, HORS_NOTE, np.uint8)
    choix = {}
    if variante is not None:
        choix = next(v for v in legende.get("variantes", []) if v["nom"] == variante)
    for z in legende.get("zones", []):
        nom = z["matiere"] if z["statut"] == "sur" else None
        nom = choix.get("matieres", {}).get(nom, nom)
        if nom and z.get("finition") and choix.get("par_finition"):
            nom = f"{nom}_{z['finition']}"
        nom = choix.get("zones", {}).get(z["nom"], nom)
        if nom is None:
            continue
        if nom not in noms:
            noms.append(nom)
        etiquettes[z["id"]] = noms.index(nom) + 1
    return etiquettes, noms


def materiau_faces(legende, zone_faces, variante=None):
    return table(legende, variante)[0][np.asarray(zone_faces)]


def lecture_carte(legende, materiau, zone, variante=None):
    """Carte de vérité d'une vue pour une variante, à partir de `materiau.png` et `zone.png`. 0 reste le fond."""
    if variante is None:
        return materiau.copy()
    carte = table(legende, variante)[0][zone]
    return np.where(zone > 0, carte, materiau).astype(np.uint8)


def variantes(legende):
    return [v["nom"] for v in legende.get("variantes", [])]


def lire_paires(chemin):
    contenu = json.loads(chemin.read_text(encoding="utf-8"))
    for p in contenu["paires"]:
        if p.get("reponse") is not None and p["reponse"] not in REPONSES_PAIRE:
            raise ValueError(f"paire {p['id']} : réponse inconnue {p['reponse']}")
    return contenu


def attendu(paire, legende=None, variante=None):
    """Vrai si les deux points doivent avoir la même étiquette, faux s'ils doivent différer, `None` si non notée.

    Deux finitions d'une même matière sont à réunir dans la lecture principale. Dans une variante, elles sont à séparer
    si la variante met les zones des deux points dans deux groupes, et à réunir sinon. De même, quand la variante cite la
    zone d'un des points, ou sa matière, ce sont ses groupes qui décident.
    """
    reponse = paire["reponse"]
    if reponse not in ("meme", "meme_finition_differente", "differente"):
        return None
    if variante is not None:
        numeros = [paire[c].get("zone", 0) for c in "ab"]
        choix = next(v for v in legende["variantes"] if v["nom"] == variante)
        citee = any(z["nom"] in choix.get("zones", {}) or (z["statut"] == "sur" and z["matiere"] in choix.get("matieres", {}))
                    for z in legende["zones"] if z["id"] in numeros)
        if citee or reponse == "meme_finition_differente":
            groupes = [int(g) for g in table(legende, variante)[0][numeros]]
            if HORS_NOTE not in groupes:
                return groupes[0] == groupes[1]
    return reponse != "differente"


def noter_paires(paires, etiquettes_a, etiquettes_b, legende=None, variante=None):
    """Part des paires bien classées. `etiquettes_a` et `_b` : étiquette prédite de chaque point, négative si aucune.

    La moyenne des deux taux (paires à réunir, paires à séparer) évite qu'une sortie constante, qui réunit tout, soit
    bien notée. Une paire « je ne sais pas » ne compte jamais.
    """
    bons = {True: [], False: []}
    for paire, a, b in zip(paires, etiquettes_a, etiquettes_b, strict=True):
        voulu = attendu(paire, legende, variante)
        if voulu is None or a < 0 or b < 0:
            continue
        bons[voulu].append((a == b) == voulu)
    taux = {cle: float(np.mean(v)) if v else float("nan") for cle, v in bons.items()}
    connus = [t for t in taux.values() if not np.isnan(t)]
    return {"score": float(np.mean(connus)) if connus else float("nan"), "reunies": taux[True], "separees": taux[False],
            "n_a_reunir": len(bons[True]), "n_a_separer": len(bons[False])}
