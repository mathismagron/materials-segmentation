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

    uv run python -m matseg.controle_couleur lego_d8 rock_d8 --methodes e027_lobes e031_regions e033_lobes e033_regions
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


def lancer(objet, methodes, scenes=tuple(PLASTIQUES)):
    d, tous, normales, vus, bornes = reel.donnees((objet,), 6000)
    points_vus = tous[vus]
    sortie = {"objet": objet, "scenes": {}}
    for scene in scenes:
        y = matiere(tous, scene)
        res = {"etiquettes": {}, "k": {}}
        for nom in ("A", "B", "gris"):
            c, palette = coloration(tous, nom)
            ancienne = hors_famille.COULEURS
            hors_famille.COULEURS = palette
            try:
                m = hors_famille.simuler(d, points_vus, PLASTIQUES[scene], y[vus], c[vus], np.random.default_rng(GRAINE_BRUIT))
            finally:
                hors_famille.COULEURS = ancienne
            dd = dict(d, m=(m / ECHELLE_RVB).astype(np.float32))
            for methode in methodes:
                debut = perf_counter()
                z, _ = bc.predire(methode, dd, tous, normales, vus, int(y.max()) + 1)
                z = np.unique(z, return_inverse=True)[1].ravel()
                res["etiquettes"].setdefault(methode, {})[nom] = z
                res["k"].setdefault(methode, {})[nom] = int(z.max() + 1)
                print(objet, scene, nom, methode, "k", int(z.max() + 1), "ari matiere", round(aj.ari(y, z), 3),
                      f"{perf_counter() - debut:.1f} s", flush=True)
        bilan = {}
        for methode in methodes:
            e = res["etiquettes"][methode]
            bilan[methode] = {"k": res["k"][methode],
                              "ari_A_B": round(aj.ari(e["A"], e["B"]), 4), "ari_A_gris": round(aj.ari(e["A"], e["gris"]), 4),
                              "ari_matiere": {n: round(aj.ari(y, e[n]), 4) for n in e}}
            if scene == "une_matiere":
                bilan[methode]["tenu"] = all(k == 1 for k in res["k"][methode].values())
            else:
                bilan[methode]["tenu"] = bool(len(set(res["k"][methode].values())) == 1 and bilan[methode]["ari_A_B"] >= 0.9
                                              and bilan[methode]["ari_A_gris"] >= 0.9)
        sortie["scenes"][scene] = bilan
    return sortie


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objets", nargs="+", help="géométrie réelle prêtée : lego_d8, rock_d8, moka_pot_d8")
    ap.add_argument("--methodes", nargs="+", default=["e027_lobes", "e031_regions", "e033_lobes", "e033_regions"])
    ap.add_argument("--scenes", nargs="+", default=list(PLASTIQUES))
    a = ap.parse_args()
    SORTIE.mkdir(parents=True, exist_ok=True)
    for objet in a.objets:
        r = lancer(objet, a.methodes, a.scenes)
        chemin = SORTIE / f"{objet}.json"
        ancien = json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {"objet": objet, "scenes": {}}
        for scene, b in r["scenes"].items():
            ancien["scenes"].setdefault(scene, {}).update(b)
        chemin.write_text(json.dumps(ancien, indent=1, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(r["scenes"], ensure_ascii=False))
