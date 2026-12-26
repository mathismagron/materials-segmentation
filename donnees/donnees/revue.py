"""Revue des désaccords entre la peinture d'un annotateur et une pré-annotation 3D. Rien n'est tranché ici.

1. `preparer` découpe, dans chaque vue peinte, les pixels où la peinture et la pré-annotation diffèrent en régions
   numérotées. Il écrit des planches de comparaison (photo, pré-annotation, peinture) et `revue/decisions.json`, où
   chaque région attend une décision.
2. Un relecteur regarde les planches (`vignette` agrandit une région, sous plusieurs éclairages) et écrit pour chaque
   région : `decision` (`peinture`, `preannotation` ou le nom d'un matériau), `portee` (`locale` : seulement les faces
   vues par les pixels de la région ; `zone` : toute la zone d'un seul tenant de la pré-annotation qui la contient,
   jusqu'aux arêtes vives et aux changements d'apparence), et `raison`. Facultatif : `distance_max_mm`, pour ne garder
   que les faces proches d'une partie déjà de ce matériau (prolonger un bord sans créer d'îlot).
3. `appliquer` part de la pré-annotation et n'y change que ce que les décisions demandent. Il refuse s'il reste une
   région sans décision.

Les fichiers vont sous `verite/annotation/<annotateur>/revue/`. Le résultat s'écrit comme une annotation,
`<annotateur>_revu` par défaut.
"""

import json
import time

import numpy as np
import scipy.sparse as sp
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from . import annotation, atelier, commun, geometrie, labels

MIN_PIXELS = 15
VOISINS = 12
SIGMA_NORMALE = 0.15
SEUIL_ZONE = 0.25
DECISIONS = "decisions.json"


def dossier(jeu, objet, annotateur):
    return annotation.dossier(jeu, objet, annotateur) / "revue"


def _source(jeu, objet, depuis):
    if (annotation.dossier(jeu, objet, depuis) / "zone_faces.npy").exists():
        raise ValueError(f"« {depuis} » est une annotation à zones : la relire avec `python -m donnees relire {objet}`")
    faces = annotation.faces_annotateur(jeu, objet, depuis)
    ignorer_dos = annotation.materiaux(jeu, objet, depuis).get("ignorer_dos", False)
    return faces, ignorer_dos


def _projection(obj, faces, k, ignorer_dos):
    carte = labels.projeter(obj, faces, k, ignorer_dos=ignorer_dos)
    carte[carte == labels.NON_COUVERT] = 0
    return carte


def _teinter(image, carte, alpha=0.5):
    sortie = image.astype(np.float32).copy()
    couleur = annotation.COULEURS[carte % len(annotation.COULEURS)].astype(np.float32)
    teinte = carte > 0
    sortie[teinte] = (1 - alpha) * sortie[teinte] + alpha * couleur[teinte]
    return sortie


def _contours(regions):
    bord = regions != ndimage.grey_erosion(regions, size=3)
    return bord & (regions > 0)


def _planche(panneaux, regions, ids, zone, zoom=2):
    v, u = zone
    morceaux = []
    for panneau in panneaux:
        p = panneau[v, u].copy()
        p[_contours(regions[v, u])] = [255, 255, 255]
        morceaux.append(p)
    image = Image.fromarray(np.concatenate(morceaux, 1).astype(np.uint8))
    image = image.resize((image.width * zoom, image.height * zoom), Image.NEAREST)
    dessin = ImageDraw.Draw(image)
    largeur = u.stop - u.start
    for numero, (cv, cu) in ids.items():
        for i in range(len(panneaux)):
            x = ((cu - u.start) + i * largeur) * zoom
            y = (cv - v.start) * zoom
            dessin.text((x + 1, y + 1), str(numero), fill=(0, 0, 0))
            dessin.text((x, y), str(numero), fill=(255, 255, 0))
    return image


def preparer(jeu, objet, annotateur, depuis, tier="d8"):
    """Découpe les désaccords en régions, écrit les planches et `decisions.json`. Garde les décisions déjà écrites."""
    obj = geometrie.charger(jeu, objet, tier)
    faces, ignorer_dos = _source(jeu, objet, depuis)
    noms = ["aucun"] + [m["nom"] for m in annotation.materiaux(jeu, objet, annotateur)["materiaux"]]
    base = dossier(jeu, objet, annotateur)
    (base / tier).mkdir(parents=True, exist_ok=True)
    anciennes = {}
    if (base / DECISIONS).exists():
        anciennes = {r["id"]: r for r in json.loads((base / DECISIONS).read_text(encoding="utf-8"))["regions"]}
    regions_json, vues = [], []
    for k, carte in annotation.cartes_peintes(jeu, objet, annotateur, tier).items():
        touche = annotation.lire_carte(atelier.chemin_touche(jeu, objet, annotateur, tier, k))
        touche = touche if touche is not None else (carte > 0).astype(np.uint8)
        pre = _projection(obj, faces, k, ignorer_dos)
        desaccord = (carte > 0) & (carte != pre)
        code = np.where(desaccord, carte.astype(np.int32) * 256 + pre, 0)
        regions = np.zeros(carte.shape, np.int32)
        ids = {}
        n = 0
        for valeur in np.unique(code[code > 0]):
            etiquettes, nombre = ndimage.label(code == valeur, structure=np.ones((3, 3)))
            for r in range(1, nombre + 1):
                pixels = etiquettes == r
                taille = int(pixels.sum())
                if taille < MIN_PIXELS:
                    continue
                n += 1
                regions[pixels] = n
                vv, uu = np.nonzero(pixels)
                identifiant = f"{k:02d}-{n}"
                peint, avant = int(valeur // 256), int(valeur % 256)
                ids[n] = (int(np.median(vv)), int(np.median(uu)))
                ancienne = anciennes.get(identifiant, {})
                meme = ancienne.get("peinture") == noms[peint] and ancienne.get("preannotation") == noms[avant]
                regions_json.append({
                    "id": identifiant, "pose": k, "pixels": taille, "peinture": noms[peint],
                    "preannotation": noms[avant] if avant else "non couvert",
                    "part_touchee": round(float(touche[pixels].mean()), 3),
                    "boite_uv": [int(uu.min()), int(vv.min()), int(uu.max()), int(vv.max())],
                    "decision": ancienne.get("decision") if meme else None,
                    "portee": ancienne.get("portee", "locale") if meme else "locale",
                    "raison": ancienne.get("raison", "") if meme else "",
                })
        masque = obj.masque(k)
        accord = float(((carte == pre) & (carte > 0)).sum() / max(((carte > 0) & (pre > 0)).sum(), 1))
        vues.append({"pose": k, "pixels_peints": int((carte > 0).sum()), "pixels_touches": int((touche > 0).sum()),
                     "accord_avec_preannotation": round(accord, 4), "regions": n})
        photo = annotation.apercu(obj, k)
        zone = _zone(masque)
        _planche([photo, _teinter(photo, pre), _teinter(photo, carte)], regions, ids, zone).save(base / tier / f"pose_{k:02d}.png")
        np.save(base / tier / f"regions_{k:02d}.npy", regions)
    contenu = {"objet": objet, "annotateur": annotateur, "preannotation": depuis, "tier": tier,
               "materiaux": noms[1:], "vues": vues, "regions": regions_json}
    (base / DECISIONS).write_text(json.dumps(contenu, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"vues": vues, "regions": len(regions_json), "planches": str(base / tier)}


def _zone(masque, marge=20):
    v, u = np.nonzero(masque)
    return (slice(max(v.min() - marge, 0), v.max() + marge + 1), slice(max(u.min() - marge, 0), u.max() + marge + 1))


def vignette(jeu, objet, annotateur, identifiant, marge=40, zoom=4):
    """Agrandit une région : maximum, minimum et écart sur les LED, pré-annotation, peinture. Rend le fichier écrit."""
    base = dossier(jeu, objet, annotateur)
    contenu = json.loads((base / DECISIONS).read_text(encoding="utf-8"))
    region = next(r for r in contenu["regions"] if r["id"] == identifiant)
    k, tier = region["pose"], contenu["tier"]
    obj = geometrie.charger(jeu, objet, tier)
    faces, ignorer_dos = _source(jeu, objet, contenu["preannotation"])
    carte = annotation.cartes_peintes(jeu, objet, annotateur, tier)[k]
    pre = _projection(obj, faces, k, ignorer_dos)
    regions = np.load(base / tier / f"regions_{k:02d}.npy")
    numero = int(identifiant.split("-")[1])
    noire = obj.noire(k)
    leds = np.maximum(np.stack([obj.image(k, led) - noire for led in range(obj.n_led)]), 0)
    echelle = np.percentile(leds.max(0)[obj.masque(k)], 99.5)
    ton = lambda x: (np.clip(x / echelle, 0, 1) ** (1 / 2.2) * 255)
    maximum, minimum = ton(leds.max(0)), ton(leds.min(0) * 4)
    ecart = ton(leds.max(0) - leds.min(0))
    u0, v0, u1, v1 = region["boite_uv"]
    zone = (slice(max(v0 - marge, 0), v1 + marge + 1), slice(max(u0 - marge, 0), u1 + marge + 1))
    seule = np.where(regions == numero, numero, 0)
    image = _planche([maximum, minimum, ecart, _teinter(maximum, pre), _teinter(maximum, carte)], seule,
                     {}, zone, zoom)
    chemin = base / tier / f"vignette_{identifiant}.png"
    image.save(chemin)
    return chemin


def _graphe_zones(obj, faces_pre, voxel):
    """Graphe des voxels de la surface : arêtes entre voisins de même étiquette a priori, coupées aux arêtes vives et
    aux changements d'apparence. Rend le nœud de chaque face et les arêtes gardées."""
    tc = obj.maillage.triangles_center
    cles = np.floor(tc / voxel).astype(np.int64)
    cles -= cles.min(0)
    etendue = cles.max(0) + 1
    _, noeud = np.unique((cles[:, 0] * etendue[1] + cles[:, 1]) * etendue[2] + cles[:, 2], return_inverse=True)
    del cles
    n = int(noeud.max()) + 1
    aire = obj.maillage.area_faces
    poids = np.bincount(noeud, aire, n)
    position = np.stack([np.bincount(noeud, tc[:, i] * aire, n) for i in range(3)], 1) / poids[:, None]
    normales = obj.maillage.face_normals
    normale = np.stack([np.bincount(noeud, normales[:, i] * aire, n) for i in range(3)], 1)
    normale /= np.maximum(np.linalg.norm(normale, axis=1, keepdims=True), 1e-12)
    votes = np.zeros((n, int(faces_pre.max()) + 1))
    np.add.at(votes, (noeud, faces_pre), aire)
    etiquette = votes.argmax(1)
    app = _apparence(obj, noeud, n, voxel)
    distance, voisin = cKDTree(position).query(position, k=VOISINS + 1, distance_upper_bound=2.5 * voxel, workers=-1)
    i = np.repeat(np.arange(n), VOISINS)
    j = voisin[:, 1:].ravel()
    ok = np.isfinite(distance[:, 1:].ravel()) & (j < n)
    i, j = i[ok], j[ok]
    w = np.exp(-(1 - np.sum(normale[i] * normale[j], axis=1)) / SIGMA_NORMALE)
    vu = app["compte"] > 0
    c = app["caracteres"]
    deux = vu[i] & vu[j]
    d = np.sum(((c[i] - c[j]) / (c[vu].std(0) + 1e-6)) ** 2, axis=1)
    w = np.where(deux, w * np.exp(-d / (2 * max(np.median(d[deux]) if deux.any() else 1.0, 1e-6))), w)
    garder = (w > SEUIL_ZONE) & (etiquette[i] == etiquette[j])
    return noeud, n, i[garder], j[garder]


def _zones_libres(noeud, n, i, j, confirmes):
    """Zone de chaque face, sans passer par les nœuds que la peinture confirme : une extension ne gagne que ce que
    personne n'a vu, ou ce que la peinture contredit."""
    garder = ~confirmes[i] & ~confirmes[j]
    G = sp.coo_matrix((np.ones(garder.sum()), (i[garder], j[garder])), shape=(n, n))
    _, zone = connected_components(G, directed=False)
    zone[confirmes] = -1 - np.arange(confirmes.sum())
    return zone[noeud]


def _confirmes(obj, jeu, objet, annotateur, tier, faces_pre, ignorer_dos, noeud, n):
    """Nœuds où un pixel peint ou laissé tel quel dit la même chose que la pré-annotation."""
    confirmes = np.zeros(n, bool)
    for k, carte in annotation.cartes_peintes(jeu, objet, annotateur, tier).items():
        pre = _projection(obj, faces_pre, k, ignorer_dos)
        v, u = np.nonzero((carte > 0) & (carte == pre))
        faces = obj.lancer(k, v, u)
        confirmes[noeud[faces[faces >= 0]]] = True
    return confirmes


def _apparence(obj, noeud, n, voxel):
    chemin = commun.interne("cache", f"apparence_{obj.jeu}_{obj.nom}_{obj.tier}_{voxel:.4f}_{n}.npz")
    if chemin.exists():
        return dict(np.load(chemin))
    sommes, compte = np.zeros((n, 4)), np.zeros(n)
    maximum = np.full(n, -np.inf)
    for k in range(obj.n_poses):
        v, u = obj.pixels_masque(k)
        faces = obj.lancer(k, v, u)
        ok = faces >= 0
        v, u, faces = v[ok], u[ok], faces[ok]
        noire = obj.noire(k)[v, u]
        valeurs = np.maximum(np.stack([obj.image(k, led)[v, u] - noire for led in range(obj.n_led)]), 0)
        mediane = np.median(valeurs, 0)
        lum_max = np.log10(valeurs.mean(2).max(0) + 1e-5)
        chroma = mediane / np.maximum(mediane.sum(1, keepdims=True), 1e-9)
        idx = noeud[faces]
        caracteres = np.stack([np.log10(mediane.mean(1) + 1e-5), lum_max, chroma[:, 0], chroma[:, 1]], 1)
        for c in range(4):
            sommes[:, c] += np.bincount(idx, caracteres[:, c], n)
        compte += np.bincount(idx, minlength=n)
        np.maximum.at(maximum, idx, lum_max)
    vu = compte > 0
    moyenne = np.zeros((n, 4))
    moyenne[vu] = sommes[vu] / compte[vu, None]
    moyenne[vu, 1] = maximum[vu]
    resultat = {"caracteres": moyenne, "compte": compte}
    np.savez(chemin, **resultat)
    return resultat


def taille_pixel(obj):
    centre = obj.maillage.bounds.mean(0)
    return float(np.median(np.linalg.norm(obj.C - centre, axis=1)) / obj.f)


def _faces_locales(obj, k, v, u, rayon):
    """Faces de face à la caméra `k` dont le centre est à moins de `rayon` d'un point touché par ces pixels."""
    trouvees, points = obj.lancer(k, v, u, points=True)
    points = points[trouvees >= 0]
    if not len(points):
        return np.zeros(0, np.int64)
    tc = obj.maillage.triangles_center
    bas, haut = points.min(0) - rayon, points.max(0) + rayon
    candidates = np.nonzero(np.all((tc >= bas) & (tc <= haut), axis=1))[0]
    distance, _ = cKDTree(points).query(tc[candidates], distance_upper_bound=rayon, workers=-1)
    candidates = candidates[np.isfinite(distance)]
    vers_camera = obj.C[k] - tc[candidates]
    return candidates[np.sum(obj.maillage.face_normals[candidates] * vers_camera, axis=1) > 0]


def _pres_de(obj, faces, cibles, distance):
    """Garde les faces à moins de `distance` mm d'une face `cibles` : prolonge une pièce sans créer d'îlot plus loin."""
    if not len(faces) or not len(cibles):
        return faces[:0]
    tc = obj.maillage.triangles_center
    bas, haut = tc[faces].min(0) - distance, tc[faces].max(0) + distance
    cibles = cibles[np.all((tc[cibles] >= bas) & (tc[cibles] <= haut), axis=1)]
    if not len(cibles):
        return faces[:0]
    d, _ = cKDTree(tc[cibles]).query(tc[faces], distance_upper_bound=distance, workers=-1)
    return faces[np.isfinite(d)]


def appliquer(jeu, objet, annotateur, sortie=None):
    """Part de la pré-annotation et applique les décisions de `decisions.json`. Rend un bilan."""
    debut = time.time()
    base = dossier(jeu, objet, annotateur)
    contenu = json.loads((base / DECISIONS).read_text(encoding="utf-8"))
    sans = [r["id"] for r in contenu["regions"] if not r.get("decision")]
    if sans:
        raise ValueError(f"{len(sans)} régions sans décision : {', '.join(sans[:20])}")
    tier, depuis = contenu["tier"], contenu["preannotation"]
    obj = geometrie.charger(jeu, objet, tier)
    faces_pre, ignorer_dos = _source(jeu, objet, depuis)
    faces = faces_pre.copy()
    noms = contenu["materiaux"]
    rayon = 1.0 * taille_pixel(obj)
    zone_face = None
    aire = obj.maillage.area_faces
    changements = []
    for region in contenu["regions"]:
        decision = region["decision"]
        if decision == "preannotation":
            continue
        cible = noms.index(region["peinture"] if decision == "peinture" else decision) + 1
        regions = np.load(base / tier / f"regions_{region['pose']:02d}.npy")
        v, u = np.nonzero(regions == int(region["id"].split("-")[1]))
        locales = _faces_locales(obj, region["pose"], v, u, rayon)
        if region.get("distance_max_mm") is not None:
            locales = _pres_de(obj, locales, np.nonzero(faces_pre == cible)[0], region["distance_max_mm"])
        if region["portee"] == "zone":
            if zone_face is None:
                noeud, n, i, j = _graphe_zones(obj, faces_pre, taille_pixel(obj))
                confirmes = _confirmes(obj, jeu, objet, annotateur, tier, faces_pre, ignorer_dos, noeud, n)
                zone_face = _zones_libres(noeud, n, i, j, confirmes)
            graines = np.unique(zone_face[locales])
            locales = np.union1d(locales, np.nonzero(np.isin(zone_face, graines[graines >= 0]))[0])
        avant = faces[locales] != cible
        faces[locales] = cible
        changements.append({"id": region["id"], "portee": region["portee"], "vers": noms[cible - 1],
                            "part_aire": round(float(aire[locales[avant]].sum() / aire.sum()), 5)})
    sortie = sortie or f"{annotateur}_revu"
    cible_dossier = annotation.dossier(jeu, objet, sortie)
    cible_dossier.mkdir(parents=True, exist_ok=True)
    np.save(cible_dossier / "materiau_faces.npy", faces)
    np.save(cible_dossier / "faces_eloignees.npy", np.zeros(len(faces), bool))
    legende = annotation.materiaux(jeu, objet, annotateur)
    legende.update({"annotateur": sortie, "ignorer_dos": ignorer_dos,
                    "methode": f"pré-annotation {depuis}, corrigée région par région d'après la peinture de "
                               f"{annotateur} ({tier}), décisions relues dans revue/{DECISIONS}"})
    (cible_dossier / "materiaux.json").write_text(json.dumps(legende, indent=1, ensure_ascii=False), encoding="utf-8")
    (cible_dossier / DECISIONS).write_text(json.dumps(contenu, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"sortie": sortie, "regions_appliquees": len(changements),
            "part_aire_changee": round(float(aire[faces != faces_pre].sum() / aire.sum()), 5),
            "changements": changements, "duree_s": round(time.time() - debut, 1)}
