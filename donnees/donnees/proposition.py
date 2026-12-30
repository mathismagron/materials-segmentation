"""Ce que partagent les propositions d'annotation écrites par un programme (`proposition_<objet>.py`).

Une proposition se calcule entièrement en mémoire, puis s'écrit d'un coup dans `annotation/<nom>/`. Elle n'est jamais écrasée si
quelqu'un a commencé à la relire : ses gestes désignent les zones et les paires par leur numéro.
"""

import io
import json
import re

import numpy as np

from . import annotation, commun, zones

CITATION = re.compile(r"@([^@\s]+)@")


def vue(pose, note, led=None, vue=None, cadre=None):
    """Une photo à montrer pour une question : sa pose, ce qu'il faut y voir, et la lampe ou la vue (`mediane`...).

    `cadre` : partie à montrer de près, (gauche, haut, droite, bas) en pixels de la photo recadrée. Sinon, toute la zone.
    """
    contenu = {"pose": pose, "note": note}
    if led is not None:
        contenu["led"] = led
    if vue is not None:
        contenu["vue"] = vue
    if cadre is not None:
        contenu["cadre"] = list(cadre)
    return contenu


def numeroter(liste):
    """Donne à chaque zone son numéro et son statut par défaut. Rend le numéro de chaque nom."""
    for i, zone in enumerate(liste):
        zone["id"] = i + 1
        zone.setdefault("statut", "sur")
    return {z["nom"]: z["id"] for z in liste}


def remplir(texte, valeurs):
    """Remplace chaque `@CLE@` par son chiffre mesuré, dans un texte ou dans tous ceux d'une liste ou d'un dictionnaire."""
    if isinstance(texte, dict):
        return {k: remplir(v, valeurs) for k, v in texte.items()}
    if isinstance(texte, list):
        return [remplir(v, valeurs) for v in texte]
    if not isinstance(texte, str):
        return texte
    manquantes = [c for c in CITATION.findall(texte) if c not in valeurs]
    if manquantes:
        raise ValueError(f"chiffres cités mais pas mesurés : {manquantes}")
    return CITATION.sub(lambda m: valeurs[m[1]], texte)


def nombre(x, chiffres=2):
    return f"{x:.{chiffres}f}".replace(".", ",")


def couleurs(surface, zone, liste, reflet, fond):
    """Chiffres cités par les textes. `R:zone` : couleur médiane du reflet. `M:zone` : part de la zone où il se mesure. `F:zone` : couleur
    loin du reflet. `P:zone` : part de la surface. `INCERTAIN` : part des zones incertaines. Rouge et bleu pour un vert de 1."""
    valeurs, aire = {}, surface.aire
    for z in liste:
        ici = zone == z["id"]
        valeurs[f"P:{z['nom']}"] = nombre(100 * aire[ici].sum() / aire.sum(), 1)
        for lettre, rvb in (("R", reflet), ("F", fond)):
            ok = ici & ~np.isnan(rvb[:, 1])
            if ok.sum() > 50:
                rouge, bleu = (np.median(rvb[ok, c] / np.maximum(rvb[ok, 1], 1e-9)) for c in (0, 2))
                valeurs[f"{lettre}:{z['nom']}"] = f"{nombre(rouge)} et {nombre(bleu)}"
                if lettre == "R":
                    valeurs[f"M:{z['nom']}"] = nombre(100 * aire[ok].sum() / aire[ici].sum(), 0)
    incertaines = [z["id"] for z in liste if z["statut"] == "incertain"]
    valeurs["INCERTAIN"] = nombre(100 * aire[np.isin(zone, incertaines)].sum() / aire.sum(), 0)
    return valeurs


def taches(surface, genre, voisines=9):
    """Numéro de la tache d'un seul tenant à laquelle appartient chaque cellule : même `genre`, de proche en proche.

    On relie les plus proches voisines, pas les cellules à distance fixe : un maillage peut être bien plus gros par endroits.
    """
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    b = cKDTree(surface.position).query(surface.position, k=voisines, workers=-1)[1].ravel()
    a = np.repeat(np.arange(len(surface)), voisines)
    lien = (genre[a] == genre[b]) & (np.einsum("ij,ij->i", surface.normale[a], surface.normale[b]) > 0)
    n = len(surface)
    return connected_components(coo_matrix((np.ones(lien.sum()), (a[lien], b[lien])), (n, n)), directed=False)[1]


def ilots(surface, genre):
    """Aire de la tache à laquelle appartient chaque cellule."""
    tache = taches(surface, genre)
    return np.bincount(tache, surface.aire)[tache]


def jamais_vues(surface, rayon):
    """Cellules qu'aucune pose ne montre, elles et leurs voisines : une seule peut manquer par hasard."""
    from . import photometrie

    vues = np.zeros(len(surface), bool)
    for k in range(surface.obj.n_poses):
        vues[surface.visibles(k)[0]] = True
    i, ok = photometrie.voisinage(surface, rayon, 20, 0.2)
    return (vues[i] & ok).sum(1) / np.maximum(ok.sum(1), 1) < 0.25


def paires(surface, zone, numeros, liste, auteur, marges=(0.8, 0.5, 0.3), ecart=2.0, dans_cadre=False):
    """Paires de points à partir de pixels : (zone, pose, colonne, ligne) deux fois, réponse, confiance, raison.

    `dans_cadre` : les pixels sont ceux de la photo recadrée sur l'objet (`cellules.cadre`), et non de la photo entière.

    Chaque point est la cellule vue par ce pixel, déplacée au besoin vers la plus proche loin d'un bord de sa zone. Une erreur
    dit quelle paire est mal visée, plutôt que de poser un point ailleurs. Longueurs en unités du maillage.
    """
    from scipy.spatial import cKDTree

    arbre = cKDTree(surface.position)
    sortie, erreurs = [], []
    for i, (a, b, reponse, confiance, raison) in enumerate(liste, start=1):
        bouts = []
        for nom, pose, colonne, ligne in (a, b):
            cadre, carte = surface.zone(pose), surface.carte(pose)
            v, u = (ligne, colonne) if dans_cadre else (ligne - cadre[0].start, colonne - cadre[1].start)
            vise = carte[v, u] if 0 <= v < carte.shape[0] and 0 <= u < carte.shape[1] else -1
            if vise < 0:
                erreurs.append(f"paire {i} : le pixel ({colonne}, {ligne}) de la pose {pose} n'est pas sur l'objet")
                continue
            vues = surface.visibles(pose)[0]
            vues = vues[zone[vues] == numeros[nom]]
            distance = np.linalg.norm(surface.position[vues] - surface.position[vise], axis=1)
            if not len(vues) or distance.min() > ecart:
                erreurs.append(f"paire {i} : la zone {nom} est loin du pixel ({colonne}, {ligne}) de la pose {pose}")
                continue
            ordre = vues[np.argsort(distance)[:3000]]
            choix = ordre[0]
            for marge in marges:
                purs = (c for c in ordre if (zone[arbre.query_ball_point(surface.position[c], marge)] == zone[c]).all())
                pur = next(purs, None)
                if pur is not None and np.linalg.norm(surface.position[pur] - surface.position[vise]) < ecart:
                    choix = pur
                    break
            bouts.append({"point": [round(float(x), 3) for x in surface.position[choix]],
                          "normale": [round(float(x), 3) for x in surface.normale[choix]], "zone": numeros[nom],
                          "poses": [k for k in range(surface.obj.n_poses) if len(surface.visibles(k, [choix])[0])]})
        if len(bouts) < 2:
            continue
        paire = {"id": i, "a": bouts[0], "b": bouts[1], "reponse": reponse, "confiance": confiance, "raison": raison, "auteur": auteur}
        if a[1] in bouts[0]["poses"] and a[1] in bouts[1]["poses"]:
            paire["pose"] = a[1]
        sortie.append(paire)
    if erreurs:
        raise ValueError("\n".join(erreurs))
    return sortie


def relectures(jeu, objet, nom):
    """Relectures de cette proposition qui contiennent au moins un geste."""
    parent = annotation.dossier(jeu, objet, nom).parent
    return [p.parent.name for p in sorted(parent.glob(f"{nom}_relu_*/journal.jsonl")) if p.stat().st_size]


def ecrire(jeu, objet, nom, legende, faces, liste_paires, fiche, limites=None):
    """Écrit la proposition entière, ou rien. Refuse de changer une proposition dont la relecture a commencé.

    `limites` : grains de surface près des limites et zone de chacun (`frontieres.py`), pour que l'atelier les montre au plus fin.
    """
    legende = zones.verifier(legende)
    oubliees = sorted(set(CITATION.findall(json.dumps([legende, liste_paires], ensure_ascii=False) + fiche)))
    if oubliees:
        raise ValueError(f"chiffres cités mais jamais remplis : {oubliees}")

    def npy(tableau):
        tampon = io.BytesIO()
        np.save(tampon, tableau)
        return tampon.getvalue()

    def texte(contenu):
        return json.dumps(contenu, indent=1, ensure_ascii=False).encode("utf-8")

    fichiers = {
        "zone_faces.npy": npy(faces), "materiau_faces.npy": npy(zones.materiau_faces(legende, faces)),
        "materiaux.json": texte(legende), "paires.json": texte({"format": 1, "paires": liste_paires}), "fiche.md": fiche.encode("utf-8"),
    }
    if limites is not None:
        grains, zone_grains = limites
        tampon = io.BytesIO()
        np.savez(tampon, position=grains.position, cellule=grains.cellule.astype(np.int32), zone=zone_grains.astype(np.uint8))
        fichiers["limites.npz"] = tampon.getvalue()
    base = annotation.dossier(jeu, objet, nom)

    def normal(octets):  # une ancienne proposition a pu être écrite avec les fins de ligne de Windows
        return octets.replace(b"\r\n", b"\n")

    changes = [f for f, octets in fichiers.items()
               if not (base / f).exists() or normal((base / f).read_bytes()) != normal(octets)]
    commencees = relectures(jeu, objet, nom)
    if commencees and set(changes) - {"fiche.md"}:
        raise ValueError(f"{objet} : la proposition « {nom} » est en cours de relecture ({', '.join(commencees)}). Écrire la nouvelle "
                         "sous un autre nom.")
    base.mkdir(parents=True, exist_ok=True)
    if limites is None:
        (base / "limites.npz").unlink(missing_ok=True)
    for f in changes:
        commun.remplacer(base / f, lambda sortie, f=f: sortie.write(fichiers[f]))
    return base, changes
