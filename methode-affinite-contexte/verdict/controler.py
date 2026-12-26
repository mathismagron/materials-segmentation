"""Contrôle les scènes préparées du verdict, sans aucun rendu Blender, et dessine une planche d'aperçu par scène.

Lancer depuis `banc-synthese/`, après `fabriquer.py preparer` :
    uv run python ../methode-affinite-contexte/verdict/controler.py [scenes]
Écrit `apercus/<scene>.png` et `apercus/controles.json` dans MATERIALS_SEG_DATA/verdict-affinite/. Ces aperçus montrent
la vérité : une méthode ne doit jamais les lire.

L'image approchée de la planche additionne les 30 LED (GGX, ombres portées, sans rebond). `ecart_bruit` compare, par
paire de matières, les 30 valeurs qu'un même pixel donnerait dans l'une ou l'autre matière, la couleur étant ajustée au
mieux (la seule intensité entre deux métaux). C'est une distance en écarts types du bruit de capteur, pour un observateur
idéal qui connaît la géométrie : une valeur faible dit que les images ne portent pas l'information, une valeur forte ne
dit pas qu'une méthode la trouve. Donnée en médiane et en 90e centile des pixels, à la pose 0 puis sur les 8 poses.
"""

import argparse
import json
import sys
from itertools import combinations

import fabriquer  # pose MATSEG_BANC et les chemins, à importer en premier

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Patch
from trimesh import Trimesh
from trimesh.ray.ray_pyembree import RayMeshIntersector

from banc.apercu import COULEURS_MATERIAUX
from banc.commun import bruit_tier, normer, synthetique
from banc.modele import repere
from banc.preparer import reglages
from banc.relief import pente_rms
from banc.verifier import Cam, leds_scene, rayons_pixels
from scenes_verdict import ECART_RUGOSITE, METAUX_COLORES, METAUX_GRIS, SCENES_VERDICT

F0 = 0.04


def paires_nettes(materiaux):
    """Paires de matières qui ne respectent aucun des critères écrits dans scenes_verdict."""
    fautes = []
    for a, b in combinations(materiaux, 2):
        relief = ("relief" in a["nom"]) != ("relief" in b["nom"])
        if a["metal"] and b["metal"]:
            net = (a["nom"] in METAUX_GRIS) != (b["nom"] in METAUX_GRIS) and {a["nom"], b["nom"]} & set(METAUX_COLORES)
        else:
            net = a["metal"] != b["metal"] or relief or abs(a["rugosite"] - b["rugosite"]) >= ECART_RUGOSITE - 1e-3
        if not net:
            fautes.append((a["nom"], b["nom"]))
    return fautes


def lancer(moteur, cam, k, cadre):
    xs, ys = np.meshgrid(np.arange(cadre["x0"], cadre["x1"]), np.arange(cadre["y0"], cadre["y1"]))
    d = rayons_pixels(cam, k, xs.ravel().astype(float), ys.ravel().astype(float))
    face = moteur.intersects_first(np.broadcast_to(cam.C[k], d.shape), d)
    return face.reshape(xs.shape), d.reshape(xs.shape + (3,))


def reflet(n, l, v, rugosite, f0):
    """Lobe GGX de Smith, sans le cosinus. n, v : [P, 3], l : [P, L, 3]. Renvoie [P, L, 3]."""
    a2 = np.maximum(rugosite, 0.03) ** 4
    h = normer(l + v[:, None])
    nh, nl = np.einsum("pi,pli->pl", n, h), np.einsum("pi,pli->pl", n, l).clip(1e-4)
    nv, vh = np.einsum("pi,pi->p", n, v).clip(1e-3)[:, None], np.einsum("pi,pli->pl", v, h)
    a2 = np.broadcast_to(a2, (len(n),))[:, None]
    distribution = a2 / (np.pi * (nh ** 2 * (a2 - 1) + 1) ** 2)
    masquage = 0.5 / (nl * np.sqrt(nv ** 2 * (1 - a2) + a2) + nv * np.sqrt(nl ** 2 * (1 - a2) + a2))
    fresnel = f0[:, None] + (1 - f0[:, None]) * ((1 - vh) ** 5)[..., None]
    return (distribution * masquage)[..., None] * fresnel


def eclairer(desc, cam, leds, k, p, n, moteur):
    """Éclairement n·l compris, zéro dans l'ombre, et directions des LED : [P, 30] et [P, 30, 3]."""
    positions = cam.C[k] + leds["position"] @ cam.R[k].T
    axes = leds["axe"] @ cam.R[k].T
    l = positions[None] - p[:, None]
    d = np.linalg.norm(l, axis=-1)
    l = l / d[..., None]
    e = leds["I0"] * np.clip(-(l * axes).sum(-1), 0, None) ** leds["mu"] / d ** 2 * np.einsum("pi,pli->pl", n, l).clip(0)
    i, j = np.nonzero(e > 0)
    ombre = moteur.intersects_any(p[i] + 0.05 * n[i] + 0.05 * l[i, j], l[i, j])
    e[i[ombre], j[ombre]] = 0
    return e * desc["exposition"]["k"], l


def reponse(e, l, n, v, albedo, m, rugosite, teinte):
    """Image de chaque pixel sous chaque LED pour une matière : [P, 30, 3]."""
    if m["metal"]:
        brdf = reflet(n, l, v, rugosite, np.broadcast_to(m["couleur_metal"], n.shape))
    else:
        brdf = 0.96 * albedo[:, None] / np.pi + reflet(n, l, v, rugosite, np.full(n.shape, F0))
    return brdf * e[..., None] * teinte


def ecart_bruit(a, b, bruit, deux_metaux):
    """Distance de a à b en écarts types du bruit, une fois b multiplié au mieux. Une valeur par pixel."""
    variance = bruit["a"] + np.array(bruit["b"]) * a
    axes = (1, 2) if deux_metaux else 1
    gain = (a * b / variance).sum(axes, keepdims=True) / np.maximum((b * b / variance).sum(axes, keepdims=True), 1e-30)
    return np.sqrt((((a - gain * b) ** 2 / variance).sum((1, 2))))


def quantiles(listes):
    x = np.concatenate(listes)
    return [round(float(q), 1) for q in np.percentile(x, (50, 90))] if len(x) else None


def simuler(desc, g, maillage, moteur, cam, leds, k, ff, d, ecarts):
    """Couleur et image approchée sous chaque LED des pixels qui touchent les faces `ff` le long des rayons `d`. Ajoute à
    `ecarts` la distance de chaque matière aux autres, sur les pixels éclairés par 5 LED au moins."""
    v, f, matiere, materiaux = g["sommets"], g["faces"], g["materiau_face"][ff], desc["materiaux"]
    coins, n_face = v[f[ff]], maillage.face_normals[ff]
    t = np.einsum("pi,pi->p", coins[:, 0] - cam.C[k], n_face) / np.einsum("pi,pi->p", d, n_face)
    p = cam.C[k] + t[:, None] * d
    aire = np.stack([np.einsum("pi,pi->p", np.cross(coins[:, (c + 1) % 3] - p, coins[:, (c + 2) % 3] - p), n_face)
                     for c in range(3)], 1).clip(1e-12)
    poids = aire / aire.sum(1, keepdims=True)
    n = normer((g["normales_sommets"][f[ff]] * poids[..., None]).sum(1)) if bool(g["lisse"]) else n_face
    albedo = (g["couleur_coin"][ff] * poids[..., None]).sum(1)
    rugosite = np.array([m["rugosite"] for m in materiaux])[matiere]
    if g["rugosite_coin"].size:
        rugosite = (g["rugosite_coin"][ff] * poids).sum(1)
    teinte, bruit = np.array(desc["leds"]["couleur"]), bruit_tier(reglages(), "d8")
    e, l = eclairer(desc, cam, leds, k, p, n, moteur)
    image = np.zeros((len(ff), len(desc["leds"]["mu"]), 3), np.float32)
    for i, m in enumerate(materiaux):
        s = np.flatnonzero(matiere == i)
        vraie = reponse(e[s], l[s], n[s], -d[s], albedo[s], m, rugosite[s], teinte)
        image[s] = vraie
        eclaire = (e[s] > 0).sum(1) >= 5
        for autre in materiaux:
            if autre is m or ("relief" in m["nom"]) != ("relief" in autre["nom"]):
                continue
            fausse = reponse(e[s], l[s], n[s], -d[s], albedo[s], autre, np.full(len(s), autre["rugosite"]), teinte)
            x = ecart_bruit(vraie, fausse, bruit, m["metal"] and autre["metal"])[eclaire]
            ecarts.setdefault(f"{m['nom']} pris pour {autre['nom']}", []).append(x)
    return albedo, image


def controler(nom, sortie):
    verite = synthetique() / nom / "verite"
    desc = json.loads((verite / "scene.json").read_text(encoding="utf-8"))
    g = dict(np.load(verite / "geometrie.npz"))
    v, f, matiere = g["sommets"], g["faces"], g["materiau_face"]
    materiaux, n_mat = desc["materiaux"], len(desc["materiaux"])
    maillage = Trimesh(v, f, process=False)
    moteur = RayMeshIntersector(maillage)
    cam, leds = Cam(desc), leds_scene(desc)
    haut = np.array(desc["plateau"]["axe"])
    e1, e2 = repere(haut)
    axes = [np.cos(t) * e1 + np.sin(t) * e2 for t in np.linspace(0, np.pi, 90)]
    hauteur = float(np.ptp(v @ haut))
    taille = max([float(np.ptp(v @ d)) for d in axes] + [hauteur])
    bilan = {"K": n_mat, "piege": desc["piege"], "taille_mm": round(taille, 1),
             "hauteur_mm": round(hauteur, 1), "faces": len(f),
             "materiaux": [f"{m['nom']} (rugosité {m['rugosite']:g}{', métal' if m['metal'] else ''})" for m in materiaux],
             "part_aire": (np.bincount(matiere, maillage.area_faces, n_mat) / maillage.area).round(4).tolist(),
             "paires_trop_proches": paires_nettes(materiaux),
             "objet_entier": all(desc["cadres"][k]["objet_entier"] for k in fabriquer.POSES),
             "faces_plates": int((maillage.area_faces < 1e-9).sum()), "notes": desc["notes"]}
    if (verite / "maillage_donne.npz").exists():
        donne = np.load(verite / "maillage_donne.npz")
        assert np.array_equal(donne["faces"], f)
        i = next(i for i, m in enumerate(materiaux) if m["nom"] == "relief")
        bilan["pente_relief"] = round(pente_rms(donne["sommets"].astype(float), v, f, matiere == i), 3)
        bilan["deplacement_max_mm"] = round(float(np.abs(donne["sommets"] - v).max()), 3)

    fig = plt.figure(figsize=(21, 12))
    grille = fig.add_gridspec(2, 21, height_ratios=[2.3, 1])
    bilan["part_visible"], ecarts = {}, {}
    for rang, k in enumerate(fabriquer.POSES):
        face, rayons = lancer(moteur, cam, k, desc["cadres"][k])
        vu = face >= 0
        carte = COULEURS_MATERIAUX[np.where(vu, matiere[face] + 1, 0)]
        parts = np.bincount(matiere[face[vu]], minlength=n_mat) / vu.sum()
        bilan["part_visible"][str(k)] = parts.round(3).tolist()
        albedo, image = simuler(desc, g, maillage, moteur, cam, leds, k, face[vu], rayons[vu], ecarts)
        if rang:
            ax = fig.add_subplot(grille[1, 3 * (rang - 1):3 * rang])
            ax.imshow(carte, interpolation="nearest")
            ax.set_title(f"pose {k}")
            ax.axis("off")
            continue
        somme = image.sum(1)
        couleur, approchee = np.zeros(carte.shape), np.zeros(carte.shape)
        couleur[vu] = albedo.clip(0, 1) ** (1 / 2.2)
        approchee[vu] = (somme / np.percentile(somme, 98)).clip(0, 1) ** (1 / 2.2)
        titres = (("matière", carte), ("couleur", couleur), ("image approchée, somme des LED", approchee))
        for c, (titre, im) in enumerate(titres):
            ax = fig.add_subplot(grille[0, 7 * c:7 * c + 7])
            ax.imshow(im, interpolation="nearest")
            ax.set_title(f"{titre}, pose {k}")
            ax.axis("off")
            if c == 0:
                ax.legend(handles=[Patch(color=COULEURS_MATERIAUX[i + 1], label=f"{x} : {parts[i]:.0%}")
                                   for i, x in enumerate(bilan["materiaux"])], loc="lower left", fontsize=8,
                          framealpha=0.85)
    bilan["ecart_bruit"] = {paire: {"pose 0": quantiles(x[:1]), "8 poses": quantiles(x)} for paire, x in ecarts.items()}
    fig.suptitle(f"{nom} : {desc['piege']}. K = {n_mat}")
    fig.tight_layout()
    fig.savefig(sortie / f"{nom}.png", dpi=75)
    plt.close(fig)
    return bilan


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenes", nargs="*", help="par défaut les neuf")
    choisies = ap.parse_args().scenes or list(SCENES_VERDICT)
    dossier = synthetique() / "apercus"
    dossier.mkdir(exist_ok=True)
    fichier = dossier / "controles.json"
    bilans = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {}
    for scene in choisies:
        bilans[scene] = controler(scene, dossier)
        resume = {c: x for c, x in bilans[scene].items() if c not in ("notes", "piege")}
        print(scene, *(f"  {c} : {json.dumps(x, ensure_ascii=False)}" for c, x in resume.items()), sep="\n", flush=True)
    fichier.write_text(json.dumps(bilans, indent=1, ensure_ascii=False), encoding="utf-8")
