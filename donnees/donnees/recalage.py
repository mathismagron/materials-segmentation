"""Recale chaque photo sur le maillage quand la calibration d'un jeu est fausse d'un pixel ou deux.

    python -m donnees.recalage minotaur --jeu bonn2011

Les couleurs vues par toutes les autres poses sont posées sur la surface, puis projetées dans la pose à recaler. Le décalage
(colonne, ligne) qui les fait le mieux coïncider avec la photo corrige le centre optique `K` de cette pose. Trois passages
suffisent : les couleurs deviennent plus nettes à chaque fois. Une pose reste telle quelle si sa photo a trop peu de détails pour
trancher (objet de couleur unie), ou si le décalage trouvé dépasse `PORTEE`. Seul `objet.json` change, avec les masques si on le
demande (`--silhouettes`, quand ce sont des silhouettes du maillage). Les masques d'origine sont alors copiés à côté. Le décalage appliqué est gardé dans chaque pose (`recalage`, en pixels) et la calibration d'origine dans
`objet_origine.json`.
"""

import argparse
import json
import shutil

import numpy as np
from PIL import Image
from scipy import ndimage

from . import annotation, cellules, commun, geometrie

PORTEE = 4  # décalage le plus grand cherché, en pixels
RESSEMBLANCE = 0.25  # corrélation minimale entre la photo et les couleurs des autres poses pour croire au décalage


def traits(image, masque):
    """Ce qui ne dépend pas de l'éclairage : teinte, et clarté sans ses variations lentes. (ligne, colonne, 3), moyenne nulle."""
    log = np.log(np.maximum(image, 1e-4) + 2e-3)
    clarte = log.mean(-1)
    poids = np.maximum(ndimage.gaussian_filter(masque.astype(np.float32), 6), 1e-3)
    lente = ndimage.gaussian_filter(np.where(masque, clarte, 0), 6) / poids
    return np.stack([np.clip(clarte - lente, -1, 1), log[..., 0] - log[..., 1], log[..., 2] - log[..., 1]], -1).astype(np.float32)


def sans_reflets(obj, k, zone, lampes=12):
    """Médiane de quelques lampes de la pose."""
    choix = np.unique(np.linspace(0, obj.n_led - 1, lampes).round().astype(int))
    noire = obj.noire(k)[zone]
    return np.median([np.maximum(obj.image(k, int(i))[zone] - noire, 0) for i in choix], axis=0).astype(np.float32)


def decalage(photo, rendu, valide, portee=PORTEE):
    """Décalage (colonne, ligne) de la photo par rapport au rendu, au dixième de pixel, et gain de ressemblance.

    Zéro si la photo ne ressemble pas assez au rendu, ou si le meilleur décalage est au bord de la portée.
    """
    dedans = ndimage.binary_erosion(valide, iterations=portee + 1)
    v, u = np.nonzero(dedans)
    if len(v) < 500:
        return np.zeros(2), 0.0
    gradients = [(ndimage.gaussian_filter(rendu[..., c], 1.0, ordre), ndimage.gaussian_filter(photo[..., c], 1.0, ordre))
                 for c in range(rendu.shape[-1]) for ordre in ((0, 1), (1, 0))]
    note = np.zeros((2 * portee + 1, 2 * portee + 1))
    for a, b in gradients:
        r = a[v, u]
        force = np.sqrt((r**2).mean() * (b[v, u] ** 2).mean()) + 1e-9
        for i in range(-portee, portee + 1):
            for j in range(-portee, portee + 1):
                note[i + portee, j + portee] += (r * b[v + i, u + j]).mean() / force
    i, j = np.unravel_index(note.argmax(), note.shape)
    if note[i, j] / len(gradients) < RESSEMBLANCE or 0 in (i, j) or 2 * portee in (i, j):
        return np.zeros(2), 0.0
    sommet = [float(j), float(i)]
    for axe, (p, ligne) in enumerate(((j, note[i]), (i, note[:, j]))):  # sommet de la parabole qui passe par trois points
        if 0 < p < len(ligne) - 1:
            creux = ligne[p - 1] - 2 * ligne[p] + ligne[p + 1]
            sommet[axe] += 0.5 * (ligne[p - 1] - ligne[p + 1]) / creux if creux < 0 else 0
    return np.array(sommet) - portee, float(note[i, j] - note[portee, portee])


def _passage(surface, images):
    """Décalage de chaque pose, d'après les couleurs que les autres poses donnent à la surface."""
    obj = surface.obj
    somme, poids = np.zeros((len(surface), 3), np.float32), np.zeros(len(surface), np.float32)
    apports = []
    for k in range(obj.n_poses):
        ids, v, u = surface.visibles(k)
        vers = obj.C[k] - surface.position[ids]
        cos = np.clip(np.einsum("ij,ij->i", vers / np.linalg.norm(vers, axis=1, keepdims=True), surface.normale[ids]), 0, 1).astype(np.float32)
        t = traits(images[k], obj.masque(k)[surface.zone(k)])
        ok = cos > 0.3
        ids, valeur, cos = ids[ok], t[v[ok], u[ok]], cos[ok]
        somme[ids] += valeur * cos[:, None]
        poids[ids] += cos
        apports.append((ids, valeur, cos, t))
    sortie = []
    for k, (ids, valeur, cos, t) in enumerate(apports):
        s, p = somme.copy(), poids.copy()
        s[ids] -= valeur * cos[:, None]
        p[ids] -= cos
        carte = surface.carte(k)
        connue = (carte >= 0) & (p[np.maximum(carte, 0)] > 0.3)
        rendu = np.where(connue[..., None], (s / np.maximum(p, 1e-6)[:, None])[np.maximum(carte, 0)], 0)
        # Les trous sont bouchés par la valeur la plus proche : un bord de trou ne doit pas compter comme un trait.
        plus_proche = ndimage.distance_transform_edt(~connue, return_distances=False, return_indices=True)
        sortie.append(decalage(t, rendu[tuple(plus_proche)], connue))
    return sortie


def recaler(jeu, objet, passages=3, silhouettes=False):
    """Corrige `objet.json`. Rend le décalage total de chaque pose et la ressemblance gagnée à chaque passage."""
    base = commun.racine() / jeu / objet
    contenu = json.loads((base / "objet.json").read_text(encoding="utf-8"))
    if not any("recalage" in pose for pose in contenu["poses"]):  # calibration d'origine, ou objet téléchargé de nouveau
        shutil.copy2(base / "objet.json", base / "objet_origine.json")
    images, gains = None, []
    for _ in range(passages):
        surface = cellules.ouvrir(jeu, objet)
        obj = surface.obj
        # Les photos gardent leur taille : on les lit une fois, en entier, et on recadre selon le masque du moment.
        if images is None:
            entier = (slice(None), slice(None))
            images = [sans_reflets(obj, k, entier) for k in range(obj.n_poses)]
        resultats = _passage(surface, [images[k][surface.zone(k)] for k in range(obj.n_poses)])
        gains.append(float(np.mean([g for _, g in resultats])))
        for pose, (d, _) in zip(contenu["poses"], resultats, strict=True):
            if np.abs(np.add(pose.get("recalage", [0, 0]), d)).max() > PORTEE:
                continue
            pose["K"][0][2] += float(d[0])
            pose["K"][1][2] += float(d[1])
            pose["recalage"] = [round(a + float(b), 2) for a, b in zip(pose.get("recalage", [0, 0]), d, strict=True)]
        commun.remplacer(base / "objet.json", lambda f: f.write(json.dumps(contenu, ensure_ascii=False).encode("utf-8")))
        if silhouettes:
            refaire_masques(geometrie.charger(jeu, objet, "d8"), base)
        if max(np.abs(d).max() for d, _ in resultats) < 0.15:
            break
    return [pose.get("recalage", [0.0, 0.0]) for pose in contenu["poses"]], gains


def refaire_masques(obj, base):
    """Remplace chaque masque par la silhouette du maillage. Le premier est gardé à côté, sous `masques_origine/`."""
    for k, pose in enumerate(obj.contenu["poses"]):
        copie = base / "masques_origine" / pose["masque"]
        if not copie.exists():
            copie.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(base / pose["masque"], copie)
        v, u = np.mgrid[:obj.masque(k).shape[0], :obj.masque(k).shape[1]]
        faces = obj.lancer(k, v.ravel(), u.ravel())
        Image.fromarray((faces.reshape(v.shape) >= 0).astype(np.uint8) * 255).save(base / pose["masque"])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("objet")
    parser.add_argument("--jeu", default="bonn2011")
    parser.add_argument("--silhouettes", action="store_true", help="refait aussi les masques, si ce sont des silhouettes du maillage")
    args = parser.parse_args()
    if any(annotation.dossier_verite(args.jeu, args.objet).glob("d*/pose_*")):
        raise SystemExit("cet objet a déjà une vérité par vue : la refaire (finaliser) après le recalage")
    decalages, gains = recaler(args.jeu, args.objet, silhouettes=args.silhouettes)
    for k, d in enumerate(decalages):
        print(f"pose {k:2} : {d[0]:+.2f} colonne, {d[1]:+.2f} ligne")
    print("ressemblance gagnée à chaque passage :", [round(g, 3) for g in gains])


if __name__ == "__main__":
    main()
