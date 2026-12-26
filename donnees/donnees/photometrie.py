"""Mesure physique simple pour annoter : combien chaque point de la surface renvoie de lumière, selon l'angle au reflet.

Aucun réseau, aucun modèle de matière. Pour chaque cellule de la surface (`cellules.py`), chaque pose et chaque lampe :

    réflectance = valeur du pixel × facteur de la lampe / cos(angle d'incidence)

rangée selon l'angle entre la normale et la direction à mi-chemin entre la lampe et la caméra. À 0 degré, on est en plein
reflet. Un métal nu est très clair en plein reflet et sombre ailleurs. Une peinture mate renvoie autant partout. On n'utilise
que la lumière directe : un rayon vers chaque lampe écarte les ombres portées. Les rebonds entre deux surfaces restent.

    python -m donnees.photometrie minotaur --jeu bonn2011

Les lampes viennent de la calibration de MARTINE, ou de `objet.json` (`lumieres`, positions dans le repère du maillage, et
`distance_reference`, distance où un diffuseur blanc face à la lampe vaut 1).
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from . import cellules, commun, geometrie

ANGLES = np.array([0.0, 3, 6, 10, 15, 22, 32, 50, 90])
COS_MIN = 0.15


def lampes(obj, k):
    """Positions des lampes de la pose `k` dans le repère du maillage, facteur de chacune et lampes utilisables.

    `facteur(d, vers)` : ce qui ramène un pixel à une réflectance, pour la distance `d` et la direction `vers` (du point à la
    lampe).
    """
    if isinstance(obj, geometrie.ObjetLibre):
        pose = obj.contenu["poses"][k]
        if "lumieres" not in pose:
            raise ValueError(f"{obj.nom} : pas de position de lampe dans objet.json")
        reference = float(obj.contenu.get("distance_reference", 1.0))
        return np.array(pose["lumieres"], float), [lambda d, vers: (d / reference) ** 2] * obj.n_led, np.ones(obj.n_led, bool)
    base = commun.racine() / "martine"
    leds = json.loads((base / "calibration/lights/anisotropic.json").read_text())["leds"]
    exclues = json.loads((base / "docs/mvps_led_exclusions.json").read_text())
    valides = np.ones(len(leds), bool)
    for liste in (exclues["all_objects"]["leds"], exclues["per_object"]["objects"].get(obj.nom, {})):
        for led, poses in liste.items():
            valides[int(led)] &= k not in poses

    def facteur(led):
        axe = obj.R[k] @ np.array(led["axis"])
        return lambda d, vers: d**2 / (led["I0"] * np.maximum(-(vers @ axe), 1e-3) ** led["mu"])

    return obj.C[k] + np.array([led["position"] for led in leds]) @ obj.R[k].T, [facteur(led) for led in leds], valides


def normales_lissees(surface, voisins=16):
    """Normale moyenne des cellules voisines du même côté : le bruit du scan fausserait l'angle au reflet."""
    from scipy.spatial import cKDTree

    portee = 3 * max(surface.taille, surface.pixel)
    distance, i = cKDTree(surface.position).query(surface.position, k=voisins, distance_upper_bound=portee, workers=-1)
    ok = np.isfinite(distance)
    i[~ok] = 0
    meme = np.einsum("ijk,ik->ij", surface.normale[i], surface.normale) > 0.7
    n = np.einsum("ijk,ij->ik", surface.normale[i], ok * meme * surface.aire[i])
    return (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)).astype(np.float32)


def mesurer_pose(surface, normales, k, somme, nombre, directe=True):
    """Ajoute les mesures de la pose `k` : somme des réflectances (angle, cellule, RVB) et nombre de mesures (angle, cellule)."""
    obj = surface.obj
    ids, v, u = surface.visibles(k)
    zone = surface.zone(k)
    points, n = surface.position[ids], normales[ids]
    vue = obj.C[k].astype(np.float32) - points
    vue /= np.linalg.norm(vue, axis=1, keepdims=True)
    de_face = np.einsum("ij,ij->i", n, vue) > COS_MIN
    ids, v, u, points, n, vue = ids[de_face], v[de_face], u[de_face], points[de_face], n[de_face], vue[de_face]
    positions, facteurs, valides = lampes(obj, k)
    noire = obj.noire(k)[zone]
    ecart = 2 * max(surface.taille, surface.pixel)
    for led in np.flatnonzero(valides):
        vers = positions[led].astype(np.float32) - points
        d = np.linalg.norm(vers, axis=1)
        vers /= d[:, None]
        cos = np.einsum("ij,ij->i", n, vers)
        ok = np.flatnonzero(cos > COS_MIN)
        if directe and len(ok):
            depart = points[ok] + ecart * n[ok]
            ok = ok[~obj.rayons.intersects_any(depart, vers[ok])]
        if not len(ok):
            continue
        demi = vers[ok] + vue[ok]
        demi /= np.linalg.norm(demi, axis=1, keepdims=True)
        angle = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", n[ok], demi), -1, 1)))
        tranche = np.clip(np.digitize(angle, ANGLES) - 1, 0, len(ANGLES) - 2)
        image = np.maximum(obj.image(k, int(led))[zone] - noire, 0)
        valeur = image[v[ok], u[ok]] * (facteurs[led](d[ok], vers[ok]) / cos[ok])[:, None]
        # Une cellule n'a qu'un pixel par photo : aucun couple (angle, cellule) en double.
        somme[tranche, ids[ok]] += valeur
        nombre[tranche, ids[ok]] += 1


def _lot(jeu, objet, tier, poses):
    surface = cellules.ouvrir(jeu, objet, tier)
    normales = np.load(chemin(jeu, objet, tier).with_name("normales.npy"))
    nombre = np.zeros((len(ANGLES) - 1, len(surface)), np.float32)
    somme = np.zeros((*nombre.shape, 3), np.float32)
    for k in poses:
        mesurer_pose(surface, normales, k, somme, nombre)
    return somme, nombre


def chemin(jeu, objet, tier):
    return cellules.dossier_cache(jeu, objet, tier) / "reflectance.npz"


def mesurer(jeu, objet, tier="d8", processus=3):
    """Réflectance moyenne (angle, cellule, RVB), NaN sans mesure, et nombre de mesures. Gardée avec le cache des cellules."""
    fichier = chemin(jeu, objet, tier)
    surface = cellules.ouvrir(jeu, objet, tier)
    marque = json.loads((fichier.parent / "pret.json").read_text())["empreinte"]
    if fichier.exists():
        with np.load(fichier) as z:
            if str(z["marque"]) == marque:
                return z["reflectance"], z["nombre"]
    np.save(fichier.with_name("normales.npy"), normales_lissees(surface))
    n = surface.obj.n_poses
    processus = min(processus, n)
    with ProcessPoolExecutor(processus) as executeur:
        lots = [executeur.submit(_lot, jeu, objet, tier, list(range(i, n, processus))) for i in range(processus)]
        somme, nombre = (sum(x) for x in zip(*(lot.result() for lot in lots), strict=True))
    with np.errstate(invalid="ignore", divide="ignore"):
        reflectance = (somme / nombre[..., None]).astype(np.float32)
    commun.remplacer(fichier, lambda f: np.savez(f, reflectance=reflectance, nombre=nombre, marque=marque))
    return reflectance, nombre


def voisinage(surface, rayon, voisins=40, accord=0.4):
    """Cellules à moins de `rayon` de chaque cellule et du même côté : indices et masque, une ligne par cellule."""
    from scipy.spatial import cKDTree

    distance, i = cKDTree(surface.position).query(surface.position, k=voisins, distance_upper_bound=rayon, workers=-1)
    ok = np.isfinite(distance)
    i[~ok] = 0
    return i, ok & (np.einsum("ijk,ik->ij", surface.normale[i], surface.normale) > accord)


def lisser(reflectance, nombre, voisins, bas, haut):
    """Réflectance RVB de chaque cellule entre les angles `bas` et `haut` (degrés), moyenne sur ses voisines, et mesures."""
    tranches = (ANGLES[:-1] >= bas) & (ANGLES[1:] <= haut)
    poids = nombre[tranches].sum(0)
    somme = (np.nan_to_num(reflectance[tranches]) * nombre[tranches][..., None]).sum(0)
    i, ok = voisins
    total = (poids[i] * ok).sum(1)
    return (somme[i] * ok[..., None]).sum(1) / np.maximum(total, 1e-9)[:, None], total


def resume(reflectance, nombre, ids):
    """Médiane de la réflectance (moyenne RVB) des cellules `ids` à chaque angle, et couleur R/V et B/V à chaque angle."""
    lignes = []
    for a in range(len(ANGLES) - 1):
        vus = ids[nombre[a, ids] > 0]
        if len(vus) < 10:
            lignes.append((np.nan, np.nan, np.nan))
            continue
        rvb = np.median(reflectance[a, vus], axis=0)
        lignes.append((float(rvb.mean()), float(rvb[0] / max(rvb[1], 1e-9)), float(rvb[2] / max(rvb[1], 1e-9))))
    return np.array(lignes)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("objet")
    parser.add_argument("--jeu", default="martine")
    parser.add_argument("--tier", default="d8")
    args = parser.parse_args()
    _, nombre = mesurer(args.jeu, args.objet, args.tier)
    print(f"{(nombre.sum(0) > 0).mean():.1%} des cellules mesurées, {chemin(args.jeu, args.objet, args.tier)}")


if __name__ == "__main__":
    main()
