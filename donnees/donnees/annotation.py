"""Annotation des matériaux d'un objet réel, de la peinture à la vérité publiée (`docs/annotation.md`).

Rangement, sous `MATERIALS_SEG_DATA/<jeu>/<objet>/verite/` :

    annotation/<annotateur>/materiaux.json        matériaux de cet annotateur
    annotation/<annotateur>/<tier>/pose_KK.png     masques peints, 0 = non peint
    annotation/<annotateur>/materiau_faces.npy     étiquette par face, après `relever`
    annotation/<annotateur>/faces_eloignees.npy    faces qu'aucune vue peinte ne voit
    annotation/<annotateur>/controle/              superpositions pour la relecture, non publiées
    materiaux.json, materiau_faces.npy, materiau_pcd.npy, <tier>/pose_KK/materiau.png, purete.png   après `finaliser`

Une annotation à zones (`zones.py`) a en plus `zone_faces.npy`, `paires.json` et `fiche.md`, et `zone.png` par pose.
"""

import json
import time

import numpy as np
from PIL import Image

from . import cloture, commun, evaluation, geometrie, labels, openillumination, paquets, zones

COULEURS = np.array([
    [0, 0, 0], [230, 25, 75], [60, 180, 75], [255, 225, 25], [0, 130, 200], [245, 130, 48], [145, 30, 180],
    [70, 240, 240], [240, 50, 230], [210, 245, 60], [250, 190, 212], [0, 128, 128], [220, 190, 255],
    [255, 237, 204], [252, 45, 115], [21, 230, 177],
], np.uint8)


def dossier_verite(jeu, objet):
    return commun.racine() / jeu / objet / "verite"


def dossier(jeu, objet, annotateur):
    return dossier_verite(jeu, objet) / "annotation" / annotateur


def chemin_carte(jeu, objet, annotateur, tier, k):
    return dossier(jeu, objet, annotateur) / tier / f"pose_{k:02d}.png"


def materiaux(jeu, objet, annotateur, noms=None):
    """Lit les matériaux de l'annotateur. Avec `noms`, ajoute ceux qui manquent, à la suite."""
    chemin = dossier(jeu, objet, annotateur) / "materiaux.json"
    contenu = json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {
        "identifiants": "0 = fond et plateau, k = materiaux[k - 1], 255 = masque non couvert par le maillage",
        "materiaux": [], "annotateur": annotateur, "doutes": [],
    }
    connus = [m["nom"] for m in contenu["materiaux"]]
    for nom in noms or []:
        if nom not in connus:
            contenu["materiaux"].append({"nom": nom, "description": ""})
            connus.append(nom)
    if noms:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(json.dumps(contenu, indent=1, ensure_ascii=False), encoding="utf-8")
    return contenu


def lire_carte(chemin):
    return np.asarray(Image.open(chemin), np.uint8) if chemin.exists() else None


def ecrire_carte(chemin, carte):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(carte.astype(np.uint8), mode="L").save(chemin)


def cartes_peintes(jeu, objet, annotateur, tier):
    cartes = {}
    for chemin in sorted((dossier(jeu, objet, annotateur) / tier).glob("pose_[0-9][0-9].png")):
        carte = lire_carte(chemin)
        if carte.any():
            cartes[int(chemin.stem.split("_")[1])] = carte
    return cartes


def apercu(obj, k):
    """Image de la pose `k` pour l'œil : maximum sur les LED, image noire soustraite, gamma 2,2, en uint8."""
    noire = obj.noire(k)
    maximum = np.max([obj.image(k, led) for led in range(obj.n_led)], axis=0) - noire
    echelle = np.percentile(maximum[obj.masque(k)], 99.5) if obj.masque(k).any() else maximum.max()
    return (np.clip(np.maximum(maximum, 0) / max(echelle, 1e-9), 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)


def choisir_vues(jeu, objet, tier="d8", n=8, pas=4, voxel=2.0):
    """Poses qui, ensemble, voient le plus de surface : choix glouton sur des voxels de `voxel` mm.

    Rend les poses choisies et la part de la surface vue par toutes les poses qu'elles couvrent.
    """
    obj = geometrie.charger(jeu, objet, tier)
    ensembles = []
    for k in range(obj.n_poses):
        v, u = obj.pixels_masque(k, pas)
        faces, lieux = obj.lancer(k, v, u, points=True)
        ensembles.append(set(map(tuple, np.floor(lieux[faces >= 0] / voxel).astype(np.int64))))
    tout = set().union(*ensembles)
    couvert, choix = set(), []
    for _ in range(n):
        k = max(range(obj.n_poses), key=lambda i: len(ensembles[i] - couvert))
        choix.append(k)
        couvert |= ensembles[k]
    return choix, len(couvert) / max(len(tout), 1)


def relever(jeu, objet, annotateur, tier="d8"):
    """Passe des masques peints au maillage. Écrit `materiau_faces.npy` et `faces_eloignees.npy` de l'annotateur."""
    obj = geometrie.charger(jeu, objet, tier)
    cartes = cartes_peintes(jeu, objet, annotateur, tier)
    faces, eloignees = labels.relever(obj, cartes)
    base = dossier(jeu, objet, annotateur)
    np.save(base / "materiau_faces.npy", faces)
    np.save(base / "faces_eloignees.npy", eloignees)
    aires = obj.maillage.area_faces
    return {"vues": sorted(cartes), "faces": len(faces), "part_eloignee": float(aires[eloignees].sum() / aires.sum()),
            "etiquettes": {int(e): float(aires[faces == e].sum() / aires.sum()) for e in np.unique(faces)}}


def uniforme(jeu, objet, annotateur, nom, etiquette=1):
    """Un seul matériau sur tout l'objet (`rock`) : étiquette `etiquette` sur toutes les faces."""
    materiaux(jeu, objet, annotateur, [nom])
    obj = geometrie.charger(jeu, objet, geometrie_tier(jeu, objet))
    base = dossier(jeu, objet, annotateur)
    np.save(base / "materiau_faces.npy", np.full(len(obj.maillage.faces), etiquette, np.uint8))
    np.save(base / "faces_eloignees.npy", np.zeros(len(obj.maillage.faces), bool))


def geometrie_tier(jeu, objet):
    tiers = sorted(p.name for p in (commun.racine() / jeu / objet / "mvps").iterdir() if (p / "sfm.json").exists())
    return tiers[-1]


def faces_annotateur(jeu, objet, annotateur):
    return np.load(dossier(jeu, objet, annotateur) / "materiau_faces.npy")


def finaliser(jeu, objet, annotateur, tiers, relecteur=None, version=1, complement=None):
    """Écrit la vérité publiable de l'objet à partir des étiquettes par face d'un annotateur.

    Une annotation à zones (`zones.py`) ajoute `zone_faces.npy`, `zone_pcd.npy`, une carte `zone.png` par vue, les paires
    et la fiche. Ses zones incertaines valent 255 dans les cartes notées, comme les pixels sans maillage. Elle doit avoir
    été validée par un relecteur (`relecture.py`) : une proposition non relue ne remplace jamais la vérité. `complement` :
    ce que le relecteur a répondu après sa validation (`cloture.py`).
    """
    base = dossier(jeu, objet, annotateur)
    contenu = materiaux(jeu, objet, annotateur)
    ignorer_dos = contenu.get("ignorer_dos", False)
    a_zones = (base / "zone_faces.npy").exists()
    if a_zones:
        if not contenu.get("proposition") or not contenu.get("relecteur"):
            raise ValueError(f"« {annotateur} » n'a pas été validée par un relecteur : `python -m donnees relire {objet}`")
        from . import relecture

        if (base / "journal.jsonl").exists() and relecture.validation_en_vigueur(base) != contenu.get("validation"):
            raise ValueError(f"« {annotateur} » a changé depuis sa dernière validation : la rouvrir et la valider de nouveau")
        zones.verifier(contenu)
        paires = zones.lire_paires(base / "paires.json")["paires"] if (base / "paires.json").exists() else []
        if complement:
            contenu, paires = cloture.completer(contenu, paires, complement)
        contenu["zones"], paires = cloture.sans_notes(contenu["zones"]), cloture.sans_notes(paires)
        zone_faces = np.load(base / "zone_faces.npy")
        inconnues = set(np.unique(zone_faces).tolist()) - {0} - {z["id"] for z in contenu["zones"]}
        if inconnues:
            raise ValueError(f"« {annotateur} » : zones sans légende {sorted(inconnues)}, valider de nouveau")
        faces = zones.materiau_faces(contenu, zone_faces)
    else:
        faces = faces_annotateur(jeu, objet, annotateur)
    verite = dossier_verite(jeu, objet)
    np.save(verite / "materiau_faces.npy", faces)
    if jeu == paquets.OPENILLUMINATION:
        # Le maillage annoté est celui du dépôt, chaque face coupée en seize : la même vérité, pour qui lit le maillage publié tel quel.
        np.save(verite / "materiau_faces_maillage_publie.npy", openillumination.vers_origine(faces))
    # Rien d'une version précédente ne doit rester à côté de la nouvelle : `notation.py` le lirait.
    for ancien in ("zone_faces.npy", "zone_pcd.npy", "paires.json", "fiche.md"):
        (verite / ancien).unlink(missing_ok=True)
    for tier in tiers:
        for ancien in (verite / tier).glob("pose_*/zone.png"):
            ancien.unlink()
    if a_zones:
        np.save(verite / "zone_faces.npy", zone_faces)
        if paires:
            (verite / "paires.json").write_text(json.dumps({"format": 1, "paires": paires}, indent=1, ensure_ascii=False),
                                                encoding="utf-8")
    gt_pcd = commun.racine() / jeu / objet / "gt" / "gt_pcd.npy"
    controles = {}
    for tier in tiers:
        obj = geometrie.charger(jeu, objet, tier)
        if tier == tiers[0] and a_zones and (base / "fiche.md").exists():
            texte = cloture.fiche((base / "fiche.md").read_text(encoding="utf-8"), contenu, paires, zone_faces,
                                  obj.maillage.area_faces, version)
            (verite / "fiche.md").write_text(texte, encoding="utf-8")
        if tier == tiers[0] and gt_pcd.exists():
            if a_zones:
                zone_pcd = labels.reporter_points(obj.maillage, zone_faces, np.load(gt_pcd))
                np.save(verite / "zone_pcd.npy", zone_pcd)
                np.save(verite / "materiau_pcd.npy", zones.materiau_faces(contenu, zone_pcd))
            else:
                np.save(verite / "materiau_pcd.npy", labels.reporter_points(obj.maillage, faces, np.load(gt_pcd)))
        non_couverts, incertains, masque_total = 0, 0, 0
        for k in range(obj.n_poses):
            vus = labels.faces_vues(obj, k, ignorer_dos=ignorer_dos)
            carte = labels.carte_depuis_faces(obj.masque(k).shape, *vus, faces)
            sortie = verite / tier / f"pose_{k:02d}"
            ecrire_carte(sortie / "materiau.png", carte)
            ecrire_carte(sortie / "purete.png", labels.purete(carte))
            if a_zones:
                # 0 : hors de l'objet, ou pixel du masque sans maillage. Sinon, le numéro de la zone.
                ecrire_carte(sortie / "zone.png", labels.carte_depuis_faces(carte.shape, *vus, zone_faces, sans_face=0))
            sans_face = int((vus[2] < 0).sum())
            non_couverts += sans_face
            incertains += int((carte == labels.NON_COUVERT).sum()) - sans_face
            masque_total += len(vus[2])
        controles[tier] = {"part_masque_non_couverte": non_couverts / max(masque_total, 1)}
        if a_zones:
            controles[tier]["part_masque_incertaine"] = incertains / max(masque_total, 1)
    contenu.update({"relecteur": relecteur or contenu.get("relecteur"), "date": time.strftime("%Y-%m-%d"),
                    "version": version, "tiers": list(tiers), "controles": controles})
    if a_zones:
        contenu["statut"] = f"relu et validé par {contenu['relecteur']}"
        contenu["identifiants"] = ("0 = fond et plateau, k = materiaux[k - 1], 255 = hors de la note : zone.png dit si "
                                   "c'est une zone incertaine (son numéro) ou un pixel sans maillage (0)")
    (verite / "materiaux.json").write_text(json.dumps(contenu, indent=1, ensure_ascii=False), encoding="utf-8")
    return controles


def _cartes_reference(verite, tier, k):
    for chemin in (verite / tier / f"pose_{k:02d}" / "materiau.png", verite / f"pose_{k:02d}" / "materiau.png"):
        if chemin.exists():
            return lire_carte(chemin)
    raise FileNotFoundError(f"pas de carte de vérité pour la pose {k}")


def comparer(jeu, objet, tier, faces_a, faces_b=None, poses=None):
    """Compare deux étiquetages par face, projetés sur les poses, aux pixels purs des deux côtés.

    Sans `faces_b`, compare à la vérité déjà écrite (`verite/<tier>/pose_KK/` ou, pour le banc, `verite/pose_KK/`).
    """
    obj = geometrie.charger(jeu, objet, tier)
    verite = dossier_verite(jeu, objet)
    a_tout, b_tout = [], []
    for k in poses if poses is not None else range(obj.n_poses):
        a = labels.projeter(obj, faces_a, k)
        b = labels.projeter(obj, faces_b, k) if faces_b is not None else _cartes_reference(verite, tier, k)
        garder = (labels.purete(a) == 1) & (labels.purete(b) == 1)
        garder &= (a > 0) & (a != labels.NON_COUVERT) & (b > 0) & (b != labels.NON_COUVERT)
        a_tout.append(a[garder])
        b_tout.append(b[garder])
    return evaluation.comparer(np.concatenate(a_tout), np.concatenate(b_tout))


def accord(jeu, objet, annotateur_a, annotateur_b, tier="d8"):
    return comparer(jeu, objet, tier, faces_annotateur(jeu, objet, annotateur_a),
                    faces_annotateur(jeu, objet, annotateur_b))


def controle(jeu, objet, annotateur, tier="d8", poses=None, n=20):
    """Superpositions image et étiquettes projetées, pour relire à l'œil. Rend le dossier écrit."""
    obj = geometrie.charger(jeu, objet, tier)
    faces = faces_annotateur(jeu, objet, annotateur)
    ignorer_dos = materiaux(jeu, objet, annotateur).get("ignorer_dos", False)
    sortie = dossier(jeu, objet, annotateur) / "controle" / tier
    sortie.mkdir(parents=True, exist_ok=True)
    poses = poses if poses is not None else np.linspace(0, obj.n_poses - 1, n).round().astype(int).tolist()
    for k in poses:
        carte = labels.projeter(obj, faces, k, ignorer_dos=ignorer_dos)
        image = apercu(obj, k).astype(np.float32)
        couleur = COULEURS[np.where(carte == labels.NON_COUVERT, 0, carte % len(COULEURS))].astype(np.float32)
        teinte = carte > 0
        image[teinte] = 0.55 * image[teinte] + 0.45 * couleur[teinte]
        image[labels.purete(carte) == 0] = [255, 255, 255]
        image[carte == labels.NON_COUVERT] = [255, 0, 255]
        Image.fromarray(image.astype(np.uint8)).save(sortie / f"pose_{k:02d}.png")
    return sortie
