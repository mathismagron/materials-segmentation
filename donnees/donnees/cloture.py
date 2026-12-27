"""Clôture d'une annotation relue : compléments donnés après la validation, et fiche finale.

La relecture d'un objet ne se modifie jamais à la main. Quand le relecteur répond ensuite autrement que dans l'atelier (par message,
par exemple), sa réponse va dans un fichier de `donnees/complements/`, que `finaliser --complement` applique en écrivant la vérité :

    {"validation": 72, "date": "2026-12-26", "pourquoi": "...",
     "raisons": {"zone": "nouvelle raison du doute"},
     "descriptions": {"matiere": "nouvelle description"},
     "paires": [{"id": 40, "reponse": "ne_sait_pas", "confiance": "sure", "raison": "..."}],
     "variantes": [{"nom": "...", "fixee_le": "...", "description": "...", "matieres": {...}}]}

`validation` est le numéro de la validation complétée : après une nouvelle relecture, le complément est à revoir, donc refusé.
Un complément ne change ni le statut ni la matière d'une zone : cela demande une relecture.
"""

import copy

import numpy as np

from . import zones

CLES = {"validation", "date", "pourquoi", "raisons", "descriptions", "paires", "variantes"}
REPONSES = {"meme": "même matière", "meme_finition_differente": "même matière, finition différente",
            "differente": "matières différentes", "ne_sait_pas": "je ne sais pas"}


def completer(legende, paires, complement):
    """Légende et paires complétées. Les originales ne changent pas."""
    if set(complement) - CLES:
        raise ValueError(f"complément : clés inconnues {sorted(set(complement) - CLES)}")
    if complement["validation"] != legende.get("validation"):
        raise ValueError(f"complément écrit pour la validation {complement['validation']}, la relecture en est à "
                         f"{legende.get('validation')} : le revoir")
    legende, paires = copy.deepcopy(legende), copy.deepcopy(paires)
    par_nom, par_id = {z["nom"]: z for z in legende["zones"]}, {p["id"]: p for p in paires}
    for nom, raison in complement.get("raisons", {}).items():
        par_nom[nom]["raison"] = raison
    for nom, description in complement.get("descriptions", {}).items():
        next(m for m in legende["materiaux"] if m["nom"] == nom)["description"] = description
    for reponse in complement.get("paires", []):
        p = par_id[reponse["id"]]
        if reponse["reponse"] not in zones.REPONSES_PAIRE or reponse["confiance"] not in zones.CONFIANCES:
            raise ValueError(f"complément : réponse inconnue pour la paire {p['id']}")
        p["premiere_reponse"] = {c: p.get(c) for c in ("reponse", "confiance")}
        p.update(reponse)
    connues = zones.variantes(legende)
    for v in complement.get("variantes", []):
        if v["nom"] in connues:
            raise ValueError(f"complément : la variante {v['nom']} existe déjà")
        legende.setdefault("variantes", []).append(v)
    legende["complement"] = {c: complement[c] for c in ("date", "pourquoi")}
    return zones.verifier(legende), paires


def sans_notes(elements):
    """Les notes libres du relecteur sont pour l'auteur de la proposition : elles ne sont pas publiées."""
    return [{c: v for c, v in e.items() if c != "commentaire"} for e in elements]


def nombre(valeur, decimales=1):
    return f"{valeur:.{decimales}f}".replace(".", ",")


def _part(valeur):
    return f"{nombre(100 * valeur)} %" if valeur >= 0.0005 else "moins de 0,1 %"


def _ligne(*cases):
    return "| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in cases) + " |"


def _reponse(z):
    if z["statut"] == "incertain":
        return "laissé incertain"
    return next((r["texte"] for r in z.get("reponses") or [] if isinstance(r, dict) and r.get("matiere") == z["matiere"]),
                f"`{z['matiere']}`")


def fiche(proposition, legende, paires, zone_faces, aires, version):
    """Fiche finale : l'état après la relecture, qui fait foi, puis la fiche de la proposition telle que le relecteur l'a lue."""
    titre, _, reste = proposition.lstrip().partition("\n")
    parts = np.bincount(zone_faces, aires, 256) / aires.sum()
    sures = [z for z in legende["zones"] if z["statut"] == "sur"]
    doutes = sorted((z for z in legende["zones"] if z["statut"] == "incertain"), key=lambda z: -parts[z["id"]])
    lisible = {z["id"]: z.get("titre") or f"`{z['nom']}`" for z in legende["zones"]}
    lignes = [titre, "",
              (f"**Version {version}, relue et validée par {legende['relecteur']} le {legende['date']}.** Cette première partie dit l'état "
               "final et fait foi. La seconde est la fiche de la proposition, telle que le relecteur l'a lue : elle garde les indices, les "
               "mesures, et des questions qui ont maintenant leur réponse."), "", "## État final", ""]
    note = sum(parts[z["id"]] for z in sures)
    utilisees = [m for m in legende["materiaux"] if any(z["matiere"] == m["nom"] for z in sures)]
    lignes += [f"{_part(note)} de la surface compte dans la note, en {len(utilisees)} matières. Le reste est incertain et n'est jamais noté.",
               "", _ligne("Matière", "Zones", "Part de la surface"), "|---|---|---|"]
    for m in utilisees:
        siennes = [z for z in sures if z["matiere"] == m["nom"]]
        lignes.append(_ligne(f"`{m['nom']}`", ", ".join(lisible[z["id"]] for z in siennes),
                             _part(sum(parts[z["id"]] for z in siennes))))
    if doutes:
        lignes += ["", "## Hors de la note", "", _ligne("Zone", "Part de la surface", "Pourquoi"), "|---|---|---|"]
        lignes += [_ligne(lisible[z["id"]], _part(parts[z["id"]]), z["raison"]) for z in doutes]
    questions = sorted((z for z in legende["zones"] if z.get("question") and z.get("decide_par") == legende["relecteur"]),
                       key=lambda z: z.get("ordre", 1000))
    if questions:
        lignes += ["", "## Réponses du relecteur", "", _ligne("Question", "Réponse"), "|---|---|"]
        lignes += [_ligne(z["question"], _reponse(z)) for z in questions]
    if paires:
        attendues = [zones.attendu(p) for p in paires]
        lignes += ["", "## Paires de points", "",
                   (f"{len(paires)} paires : {attendues.count(True)} à réunir, {attendues.count(False)} à séparer, "
                    f"{attendues.count(None)} « je ne sais pas », jamais notées.")]
        changees = [p for p in paires if p.get("proposition") and p["proposition"]["reponse"] != p["reponse"]]
        if changees:
            lignes += ["", "Réponses qui diffèrent de la proposition :", ""]
            lignes += [f"- paire {p['id']} ({lisible[p['a']['zone']]}, {lisible[p['b']['zone']]}) : « {REPONSES[p['reponse']]} » au lieu "
                       f"de « {REPONSES[p['proposition']['reponse']]} »" + (f". {p['raison']}" if p.get("premiere_reponse") else "")
                       for p in changees]
    if legende.get("variantes"):
        lignes += ["", "## Variantes, fixées avant toute note", "",
                   "Le score principal et ceux des variantes se donnent toujours ensemble.", ""]
        lignes += [f"- `{v['nom']}` : {v.get('description', '')}" for v in legende["variantes"]]
    return "\n".join([*lignes, "", "---", "", "# Fiche de la proposition, avant la relecture", reste.rstrip()]) + "\n"
