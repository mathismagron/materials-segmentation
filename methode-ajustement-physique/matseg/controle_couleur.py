"""E032 : contrôle par changement de couleur. La couleur ne doit jamais changer la segmentation (P1).

On garde la géométrie, les poses, les LED, les ombres et les drapeaux d'un objet réel de MARTINE. On remplace ses
mesures par une simulation hors de la famille du modèle (`hors_famille.simuler` : lobe de Beckmann, Fresnel, diffus
qui baisse aux angles rasants, normales fausses de 5°, bruit, ombres manquées). Chaque scène est simulée trois fois,
**avec le même tirage de bruit**, et seule la couleur diffuse change :

- `A` et `B` : deux cartes de couleur indépendantes l'une de l'autre et des matières (cellules de Voronoï, palette
  du noir au blanc en passant par des couleurs saturées)
- `gris` : un seul albédo gris pour tous les points

Scènes : `une_matiere` (un plastique), `deux_matieres` (deux plastiques de rugosités différentes, de part et d'autre
d'un plan). Aucune méthode n'y est réglée, aucun calcul n'a besoin de Blender : quelques secondes par simulation.

Ce qu'on mesure, pour chaque méthode : le nombre de matériaux sous chaque coloration, l'ARI entre les étiquettes de
deux colorations (1 si la couleur ne change rien), et l'ARI contre la matière. Une partition constante est stable
même quand elle est fausse : l'ARI contre la matière se lit à côté.

    uv run python -m matseg.controle_couleur lego_d8 rock_d8 --methodes couleur e027_lobes e031_regions e035_lobes e035_regions
    uv run python -m matseg.controle_couleur lego_d8 rock_d8 --bilan
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.spatial import cKDTree

from matseg import ajustement as aj
from matseg import banc_cluster as bc
from matseg import hors_famille, reel
from matseg.echelle import ECHELLE_RVB

SORTIE = Path("runs/E032")
PALETTE = np.array([[0.04, 0.04, 0.04], [0.85, 0.85, 0.85], [0.7, 0.08, 0.06], [0.06, 0.5, 0.1], [0.05, 0.1, 0.7],
                    [0.8, 0.7, 0.05], [0.35, 0.2, 0.1], [0.5, 0.5, 0.5]])
GRIS = np.array([[0.4, 0.4, 0.4]])
CELLULES = 12
PLASTIQUES = {"une_matiere": [(0.15, [0.04] * 3, False)],
              "deux_matieres": [(0.04, [0.04] * 3, False), (0.3, [0.04] * 3, False)]}
GRAINE_BRUIT = 7


def coloration(points, nom):
    """Indice de couleur de chaque point dans `PALETTE` (ou `GRIS`)."""
    if nom == "gris":
        return np.zeros(len(points), int), GRIS
    rng = np.random.default_rng({"A": 1, "B": 2}[nom])
    centres = points[rng.choice(len(points), CELLULES, replace=False)]
    cellule = cKDTree(centres).query(points)[1]
    return rng.permutation(np.resize(np.arange(len(PALETTE)), CELLULES))[cellule], PALETTE


def matiere(points, scene):
    if scene == "une_matiere":
        return np.zeros(len(points), int)
    centre = points.mean(0)
    axe = np.linalg.svd(points - centre, full_matrices=False)[2][0]
    return ((points - centre) @ axe > 0).astype(int)


def etiquettes(objet, scene, nom, methode, d, tous, normales, vus):
    """Étiquettes d'une méthode pour une coloration, gardées dans `runs/E032/<objet>/<scène>/`."""
    chemin = SORTIE / objet / scene / f"{nom}_{methode}.npy"
    if chemin.exists():
        return np.load(chemin)
    y = matiere(tous, scene)
    c, palette = coloration(tous, nom)
    ancienne = hors_famille.COULEURS
    hors_famille.COULEURS = palette
    try:
        m = hors_famille.simuler(d, tous[vus], PLASTIQUES[scene], y[vus], c[vus], np.random.default_rng(GRAINE_BRUIT))
    finally:
        hors_famille.COULEURS = ancienne
    dd = dict(d, m=(m / ECHELLE_RVB).astype(np.float32))
    debut = perf_counter()
    z, _ = bc.predire(methode, dd, tous, normales, vus, int(y.max()) + 1)
    z = np.unique(z, return_inverse=True)[1].ravel()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    np.save(chemin, z)
    print(objet, scene, nom, methode, "k", int(z.max() + 1), "ari matiere", round(aj.ari(y, z), 3),
          "ari couleur", round(aj.ari(c, z), 3), f"{perf_counter() - debut:.1f} s", flush=True)
    return z


def bilan(objet):
    """Nombre de matériaux, ARI entre colorations et contre la matière, critère tenu ou non, à partir du cache."""
    sortie = {}
    for dossier in sorted((SORTIE / objet).glob("*")):
        scene = dossier.name
        pts = np.load(SORTIE / objet / "points.npy")
        y = matiere(pts, scene)
        methodes = sorted({f.stem.split("_", 1)[1] for f in dossier.glob("*.npy")})
        sortie[scene] = {}
        for methode in methodes:
            e = {n: np.load(dossier / f"{n}_{methode}.npy") for n in ("A", "B", "gris") if (dossier / f"{n}_{methode}.npy").exists()}
            b = {"k": {n: int(z.max() + 1) for n, z in e.items()},
                 "ari_matiere": {n: round(aj.ari(y, z), 4) for n, z in e.items()},
                 "ari_couleur": {n: round(aj.ari(coloration(pts, n)[0], z), 4) for n, z in e.items() if n != "gris"}}
            if len(e) == 3:
                b["ari_A_B"], b["ari_A_gris"] = round(aj.ari(e["A"], e["B"]), 4), round(aj.ari(e["A"], e["gris"]), 4)
                b["invariance"] = bool(len(set(b["k"].values())) == 1 and b["ari_A_B"] >= 0.9 and b["ari_A_gris"] >= 0.9)
                b["tenu"] = b["invariance"] and (scene != "une_matiere" or all(k == 1 for k in b["k"].values()))
            sortie[scene][methode] = b
    (SORTIE / f"{objet}.json").write_text(json.dumps(sortie, indent=1, ensure_ascii=False), encoding="utf-8")
    return sortie


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objets", nargs="+", help="géométrie réelle prêtée : lego_d8, rock_d8, moka_pot_d8")
    ap.add_argument("--methodes", nargs="+", default=["e027_lobes", "e031_regions", "e035_lobes", "e035_regions"])
    ap.add_argument("--scenes", nargs="+", default=list(PLASTIQUES))
    ap.add_argument("--colorations", nargs="+", default=["A", "B", "gris"])
    ap.add_argument("--bilan", action="store_true")
    a = ap.parse_args()
    for objet in a.objets:
        if not a.bilan:
            d, tous, normales, vus, bornes = reel.donnees((objet,), 6000)
            (SORTIE / objet).mkdir(parents=True, exist_ok=True)
            np.save(SORTIE / objet / "points.npy", tous)
            for scene in a.scenes:
                for nom in a.colorations:
                    for methode in a.methodes:
                        etiquettes(objet, scene, nom, methode, d, tous, normales, vus)
        print(json.dumps(bilan(objet), ensure_ascii=False))
