"""Recale chaque photo sur le maillage quand la calibration d'un jeu est fausse d'un pixel ou deux.

    python -m donnees.recalage minotaur --jeu bonn2011

Les couleurs vues par toutes les autres poses sont posées sur la surface, puis projetées dans la pose à recaler. Le décalage
(colonne, ligne) qui les fait le mieux coïncider avec la photo corrige le centre optique `K` de cette pose. Trois passages
suffisent : les couleurs deviennent plus nettes à chaque fois. Une pose reste telle quelle si sa photo a trop peu de détails pour
trancher (objet de couleur unie), ou si le décalage trouvé dépasse `PORTEE`. Seul `objet.json` change, avec les masques si on le
demande (`--silhouettes`, quand ce sont des silhouettes du maillage). Les masques d'origine sont alors copiés à côté. Le décalage appliqué est gardé dans chaque pose (`recalage`, en pixels) et la calibration d'origine dans
`objet_origine.json`.

Sur un tissu ou une fourrure, les fibres brouillent la comparaison et l'outil répond zéro partout. `--teinte` ne compare alors que la
couleur, et `--flou` (en pixels) efface les fibres.
"""

import argparse
import json
import shutil
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image
from scipy import ndimage

from . import annotation, cellules, commun, geometrie, paquets

PORTEE = 4  # décalage le plus grand cherché, en pixels
RESSEMBLANCE = 0.25  # corrélation minimale entre la photo et les couleurs des autres poses pour croire au décalage


def traits(image, masque, teinte=False):
    """Ce qui ne dépend pas de l'éclairage : teinte, et clarté sans ses variations lentes. (ligne, colonne, 3), moyenne nulle."""
    log = np.log(np.maximum(image, 1e-4) + 2e-3)
    if teinte:
        log = np.log(np.maximum(image, 0) + 0.02)  # une ombre n'a pas de teinte fiable
        return np.stack([log[..., 0] - log[..., 1], log[..., 2] - log[..., 1], log[..., 0] - log[..., 2]], -1).astype(np.float32)
    clarte = log.mean(-1)
    poids = np.maximum(ndimage.gaussian_filter(masque.astype(np.float32), 6), 1e-3)
    lente = ndimage.gaussian_filter(np.where(masque, clarte, 0), 6) / poids
    return np.stack([np.clip(clarte - lente, -1, 1), log[..., 0] - log[..., 1], log[..., 2] - log[..., 1]], -1).astype(np.float32)


def sans_reflets(obj, k, zone, lampes=12):
    """Médiane de quelques lampes de la pose, ou centile propre à l'objet (`Objet.sans_reflets`)."""
    choix = np.unique(np.linspace(0, obj.n_led - 1, lampes).round().astype(int))
    noire = obj.noire(k)[zone]
    return obj.sans_reflets([np.maximum(obj.image(k, int(i))[zone] - noire, 0) for i in choix]).astype(np.float32)


def decalage(photo, rendu, valide, portee=PORTEE, flou=1.0, points=None):
    """Décalage (colonne, ligne) de la photo par rapport au rendu, au dixième de pixel, et gain de ressemblance.

    Zéro si la photo ne ressemble pas assez au rendu, ou si le meilleur décalage est au bord de la portée. `points` : nombre de pixels
    comparés, tous par défaut.
    """
    dedans = ndimage.binary_erosion(valide, iterations=portee + 1)
    v, u = np.nonzero(dedans)
    if len(v) < 500:
        return np.zeros(2), 0.0
    if points is not None and len(v) > points:
        choix = np.random.default_rng(0).choice(len(v), points, replace=False)
        v, u = v[choix], u[choix]
    gradients = [(ndimage.gaussian_filter(rendu[..., c], flou, ordre), ndimage.gaussian_filter(photo[..., c], flou, ordre))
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


def _passage(surface, images, teinte=False, **reglages):
    """Décalage de chaque pose, d'après les couleurs que les autres poses donnent à la surface."""
    obj = surface.obj
    somme, poids = np.zeros((len(surface), 3), np.float32), np.zeros(len(surface), np.float32)
    apports = []
    for k in range(obj.n_poses):
        ids, v, u = surface.visibles(k)
        vers = obj.C[k] - surface.position[ids]
        cos = np.clip(np.einsum("ij,ij->i", vers / np.linalg.norm(vers, axis=1, keepdims=True), surface.normale[ids]), 0, 1).astype(np.float32)
        t = traits(images[k], obj.masque(k)[surface.zone(k)], teinte)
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
        sortie.append(decalage(t, rendu[tuple(plus_proche)], connue, **reglages))
    return sortie


def recaler(jeu, objet, passages=3, silhouettes=False, teinte=False, flou=1.0, portee=PORTEE):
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
        resultats = _passage(surface, [images[k][surface.zone(k)] for k in range(obj.n_poses)], teinte, flou=flou, portee=portee,
                             points=60_000 if teinte else None)
        gains.append(float(np.mean([g for _, g in resultats])))
        for pose, (d, _) in zip(contenu["poses"], resultats, strict=True):
            if np.abs(np.add(pose.get("recalage", [0, 0]), d)).max() > portee:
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


def _traits_fins(surface, k):
    """Teinte sous les lampes qui éclairent le mieux, et clarté fine sans reflets : les plis et les sillons s'y voient dans toutes les poses."""
    from . import photos

    nom = surface.obj.jeu, surface.obj.nom, surface.obj.tier, k
    log = []
    for chemin in (photos.eclairee(*nom), photos.preparer_pose(*nom) / "mediane.jpg"):
        with Image.open(chemin) as im:
            log.append(np.log((np.asarray(im).astype(np.float32) / 255) ** photos.GAMMA + 0.02))
    clarte, masque = log[1].mean(-1), surface.carte(k) >= 0
    poids = np.maximum(ndimage.gaussian_filter(masque.astype(np.float32), 10), 1e-3)
    fine = np.where(masque, clarte - ndimage.gaussian_filter(np.where(masque, clarte, 0), 10) / poids, 0)
    t = np.stack([log[0][..., 0] - log[0][..., 1], log[0][..., 2] - log[0][..., 1], 0.5 * np.clip(fine, -1, 1)], -1)
    return ndimage.gaussian_filter(t, (0.7, 0.7, 0)).astype(np.float32)


def _glissement(rendu, photo, connue, portee, pas, fenetre, rappel):
    """Décalage (ligne, colonne) de la photo par rapport au rendu, sur une grille de `pas` pixels : le plus petit écart de teinte autour de chaque point.

    `rappel` : ce que coûte un pixel de décalage au carré. Le long d'un sillon droit, rien ne fixe le décalage : il reste alors au plus petit.
    """
    h, w = connue.shape
    gh, gw = h // pas, w // pas
    marge = np.pad(photo, ((portee, portee), (portee, portee), (0, 0)), mode="edge")
    n = 2 * portee + 1

    def bloc(a):
        return a[:gh * pas, :gw * pas].reshape(gh, pas, gw, pas).mean((1, 3))

    poids = ndimage.gaussian_filter(bloc(connue.astype(np.float32)), fenetre / pas)
    cout = np.empty((n, n, gh, gw), np.float32)
    for i in range(n):
        for j in range(n):
            e = ((rendu - marge[i:i + h, j:j + w]) ** 2).sum(-1)
            cout[i, j] = ndimage.gaussian_filter(bloc(np.where(connue, np.minimum(e, 0.5), 0)), fenetre / pas) / np.maximum(poids, 1e-3)
    axe = np.arange(n) - portee
    cout += rappel * (axe[:, None, None, None] ** 2 + axe[None, :, None, None] ** 2)
    plat = cout.reshape(n * n, -1)
    m = plat.argmin(0)
    i, j = np.clip(m // n, 1, n - 2), np.clip(m % n, 1, n - 2)
    c = np.arange(plat.shape[1])
    cube = cout.reshape(n, n, -1)
    d = []
    for a, b, centre in ((cube[i - 1, j, c], cube[i + 1, j, c], i), (cube[i, j - 1, c], cube[i, j + 1, c], j)):
        courbure = np.maximum(a + b - 2 * cube[i, j, c], 1e-9)
        d.append(centre - portee + np.clip(0.5 * (a - b) / courbure, -0.5, 0.5))
    sur = (poids > 0.05).astype(np.float32)
    champ = np.stack(d, -1).reshape(gh, gw, 2)
    lisse = [ndimage.gaussian_filter(champ[..., x] * sur * poids, 2) / np.maximum(ndimage.gaussian_filter(sur * poids, 2), 1e-3) for x in (0, 1)]
    return np.stack(lisse, -1).astype(np.float32)


ETAPES = ((5, 8, 16, 2), (2, 4, 8, 3))  # portée, pas de la grille, fenêtre de comparaison (pixels) et nombre de passages, du plus gros au plus fin


def _regrille(grille, avant, pas, forme):
    """La même grille de décalages, à un autre pas."""
    yy, xx = np.meshgrid(np.arange(forme[0] // pas + 2) * pas / avant, np.arange(forme[1] // pas + 2) * pas / avant, indexing="ij")
    return np.stack([ndimage.map_coordinates(grille[..., c], [np.minimum(yy, grille.shape[0] - 1), np.minimum(xx, grille.shape[1] - 1)], order=1) for c in (0, 1)], -1)


def deformer(jeu, objet, etapes=ETAPES, rappel=0.0004, nettete=4, depuis=False):
    """Écrit `deformation.npz` et l'annonce dans `objet.json`. Rend l'écart de teinte moyen entre photos et consensus, à chaque passage.
    `depuis` : repart du fichier existant au lieu de zéro.

    À chaque passage, les photos posent leurs couleurs sur la surface, surtout celles qui la voient de face (`nettete` : puissance du cosinus). Chaque
    photo est ensuite comparée, petit morceau par petit morceau, à ce que disent les autres.
    """
    from . import frontieres

    base = commun.racine() / jeu / objet
    contenu = json.loads((base / "objet.json").read_text(encoding="utf-8"))
    grilles, avant = None, None
    if depuis and contenu.get("deformation"):
        with np.load(base / contenu["deformation"]) as z:
            grilles, avant = [z[f"pose_{k:02d}"] for k in range(len(contenu["poses"]))], int(z["pas"])
    else:
        contenu.pop("deformation", None)
        commun.remplacer(base / "objet.json", lambda f: f.write(json.dumps(contenu, ensure_ascii=False).encode("utf-8")))
    ecarts, traits_poses = [], None
    tours = [(portee, pas, fenetre) for portee, pas, fenetre, passages in etapes for _ in range(passages)]
    for tour in range(len(tours) + 1):
        portee, pas, fenetre = tours[min(tour, len(tours) - 1)]
        surface = cellules.ouvrir(jeu, objet)
        obj = surface.obj
        if traits_poses is None:
            traits_poses = [_traits_fins(surface, k) for k in range(obj.n_poses)]
        somme, poids, apports = np.zeros((len(surface), 3), np.float32), np.zeros(len(surface), np.float32), []
        for k in range(obj.n_poses):
            ids = surface.visibles(k)[0]
            vers = obj.C[k] - surface.position[ids]
            cos = np.einsum("ij,ij->i", vers, surface.normale[ids]) / np.linalg.norm(vers, axis=1)
            ids, cos = ids[cos > 0.3], (cos[cos > 0.3] ** nettete).astype(np.float32)
            v, u, _ = obj.projeter(k, surface.position[ids])
            cadre = surface.zone(k)
            valeur = frontieres.lire(traits_poses[k], v - cadre[0].start, u - cadre[1].start).astype(np.float32)
            somme[ids] += valeur * cos[:, None]
            poids[ids] += cos
            apports.append((ids, valeur, cos))
        ecarts.append(float(np.mean([np.average(((somme[i] / poids[i][:, None] - x) ** 2).sum(1), weights=c) for i, x, c in apports])))
        if tour == len(tours):
            break
        nouvelles = []

        def pose(k):
            ids, valeur, cos = apports[k]
            s, p = somme.copy(), poids.copy()
            s[ids] -= valeur * cos[:, None]
            p[ids] -= cos
            carte = surface.carte(k)
            connue = (carte >= 0) & (p[np.maximum(carte, 0)] > 0.05)
            rendu = np.where(connue[..., None], (s / np.maximum(p, 1e-6)[:, None])[np.maximum(carte, 0)], 0)
            return _glissement(rendu, traits_poses[k], connue, portee, pas, fenetre, rappel)

        with ThreadPoolExecutor(3) as executeur:
            champs = list(executeur.map(pose, range(obj.n_poses)))
        for k, champ in enumerate(champs):
            # Le champ est dans le cadre de l'objet : on l'étend à la photo entière, en gardant sa valeur au bord. La photo est décalée de `champ`
            # par rapport au rendu, donc ce pixel de la photo montre ce que le maillage projette à `- champ`.
            h, w = obj.masque(k).shape
            cadre = surface.zone(k)
            gy, gx = np.arange(h // pas + 2) * pas, np.arange(w // pas + 2) * pas
            iy = np.clip((gy - cadre[0].start) / pas - 0.5, 0, champ.shape[0] - 1)
            ix = np.clip((gx - cadre[1].start) / pas - 0.5, 0, champ.shape[1] - 1)
            yy, xx = np.meshgrid(iy, ix, indexing="ij")
            etendu = np.stack([ndimage.map_coordinates(champ[..., c], [yy, xx], order=1) for c in (0, 1)], -1)
            nouvelles.append((_regrille(grilles[k], avant, pas, (h, w)) if grilles else 0) - etendu)
        grilles, avant = nouvelles, pas
        commun.remplacer(base / paquets.DEFORMATION, lambda f: np.savez_compressed(f, pas=pas, **{f"pose_{k:02d}": g.astype(np.float32) for k, g in enumerate(grilles)}))
        contenu["deformation"] = paquets.DEFORMATION
        commun.remplacer(base / "objet.json", lambda f: f.write(json.dumps(contenu, ensure_ascii=False).encode("utf-8")))
    return ecarts, grilles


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
    parser.add_argument("--teinte", action="store_true", help="compare la couleur seule, pour un tissu ou une fourrure")
    parser.add_argument("--flou", type=float, default=1.0, help="pixels")
    parser.add_argument("--portee", type=int, default=PORTEE, help="décalage le plus grand, en pixels")
    parser.add_argument("--passages", type=int, default=3)
    parser.add_argument("--local", action="store_true", help="ensuite, un décalage qui varie d'un endroit à l'autre de la photo (`deformer`)")
    args = parser.parse_args()
    if any(annotation.dossier_verite(args.jeu, args.objet).glob("d*/pose_*")):
        raise SystemExit("cet objet a déjà une vérité par vue : la refaire (finaliser) après le recalage")
    if args.local:
        ecarts, grilles = deformer(args.jeu, args.objet)
        print("écart de teinte à chaque passage :", [round(e, 5) for e in ecarts])
        print("décalage médian et 95e centile, par pose :", [tuple(np.percentile(np.linalg.norm(g, axis=-1), [50, 95]).round(1).tolist()) for g in grilles])
        return
    decalages, gains = recaler(args.jeu, args.objet, silhouettes=args.silhouettes, teinte=args.teinte, flou=args.flou,
                              portee=args.portee, passages=args.passages)
    for k, d in enumerate(decalages):
        print(f"pose {k:2} : {d[0]:+.2f} colonne, {d[1]:+.2f} ligne")
    print("ressemblance gagnée à chaque passage :", [round(g, 3) for g in gains])


if __name__ == "__main__":
    main()
