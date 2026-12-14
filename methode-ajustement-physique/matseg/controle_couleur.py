"""E032 et E036 : contrôle par changement de couleur, de bruit et de frontière.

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

Avec --etendu (E036), on tourne aussi la coupe vers le deuxième axe principal et on rejoue A avec un
autre bruit de mesure (A2). Le témoin géométrique donne les morceaux bruts d'E018, sans regarder la lumière.
Les géométries du banc se préparent avec `python -m matseg.banc_exr s04_facettes s05_rock`.

    uv run python -m matseg.controle_couleur lego_d8 rock_d8 --methodes couleur e027_lobes e031_regions e035_lobes e035_regions
    uv run python -m matseg.controle_couleur lego_d8 rock_d8 --bilan
    uv run python -m matseg.controle_couleur s04_facettes s05_rock --etendu --methodes couleur e018 e016
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.spatial import cKDTree

from matseg import ajustement as aj
from matseg import banc_cluster as bc
from matseg import banc_exr, hors_famille, pics, pics_angles, reel
from matseg.echelle import ECHELLE_RVB

SORTIE = Path("runs/E032")
SORTIE_ETENDUE = Path("runs/E036")
PALETTE = np.array([[0.04, 0.04, 0.04], [0.85, 0.85, 0.85], [0.7, 0.08, 0.06], [0.06, 0.5, 0.1], [0.05, 0.1, 0.7],
                    [0.8, 0.7, 0.05], [0.35, 0.2, 0.1], [0.5, 0.5, 0.5]])
GRIS = np.array([[0.4, 0.4, 0.4]])
CELLULES = 12
PLASTIQUES = {"une_matiere": [(0.15, [0.04] * 3, False)],
              "deux_matieres": [(0.04, [0.04] * 3, False), (0.3, [0.04] * 3, False)]}
GRAINE_BRUIT = 7
TRANSVERSE = "deux_matieres_transverse"
COURBE = "deux_matieres_courbe"  # E042 : calotte autour d'un point tiré, frontière courbe sans lien avec les axes
PART_COURBE = 0.35
E042 = ("e042_ps", "e042_ps_brut", "e042_hybride", "e043_combine")
ARETES = "deux_matieres_aretes"
ALIGNEE = "couleur_alignee"
COLORATIONS = ("A", "B", "gris")
POINTS = 6000


def cellules(points, nom):
    """Cellules de Voronoï et indice de couleur de chaque cellule."""
    rng = np.random.default_rng({"A": 1, "B": 2}[nom])
    centres = points[rng.choice(len(points), CELLULES, replace=False)]
    cellule = cKDTree(centres).query(points)[1]
    return cellule, rng.permutation(np.resize(np.arange(len(PALETTE)), CELLULES))


def coloration(points, nom, y=None):
    """Indice de couleur de chaque point dans `PALETTE` (ou `GRIS`)."""
    if nom == "gris":
        return np.zeros(len(points), int), GRIS
    cellule, couleurs = cellules(points, "A" if nom == ALIGNEE else nom)
    c = couleurs[cellule]
    if nom == ALIGNEE:
        # Seule la simulation connaît la vérité. Ne changer que les cellules effectivement coupées.
        coupees = np.intersect1d(cellule[y == 0], cellule[y == 1])
        change = (y == 1) & np.isin(cellule, coupees)
        c[change] = (c[change] + 1) % len(PALETTE)
    return c, PALETTE


def matiere(points, scene, normales=None):
    if scene == ARETES:
        from scipy.cluster.vq import kmeans2

        if normales is None or len(normales) != len(points):
            raise ValueError("La scène par arêtes demande une normale par point")
        _, y = kmeans2(normales, 2, minit="++", seed=0, missing="raise")
        return y
    if scene == "une_matiere":
        return np.zeros(len(points), int)
    if scene == COURBE:
        graine = points[np.random.default_rng(5).integers(len(points))]
        distance = np.linalg.norm(points - graine, axis=1)
        return (distance <= np.quantile(distance, PART_COURBE)).astype(int)
    centre = points.mean(0)
    axe = np.linalg.svd(points - centre, full_matrices=False)[2][1 if scene == TRANSVERSE else 0]
    return ((points - centre) @ axe > 0).astype(int)


def donnees(objet):
    """Les directions et drapeaux viennent de la table. Aucune intensité d'origine ne sert à la prédiction."""
    if objet in banc_exr.NOMS + banc_exr.GEOMETRIES_CONTROLE:
        d = banc_exr.charger(objet)
        d["local"], d["obs_pose"] = d["point"], d["pose"]
        return d, d["p"], d["n"], d["vus"]
    if objet.endswith("_d8") and objet[:-3] in bc.SCENES:
        # E042 : tables du banc au format de MARTINE, quand les archives EXR brutes d'E036 manquent.
        t, _ = bc.table(objet[:-3])
        return bc.donnees([t], POINTS)[:4]
    return reel.donnees((objet,), POINTS)[:4]


def simuler(d, tous, vus, scene, nom, normales=None):
    y = matiere(tous, scene, normales)
    c, palette = coloration(tous, "A" if nom == "A2" else nom, y)
    mats = PLASTIQUES["deux_matieres" if scene in (TRANSVERSE, COURBE, ARETES) else scene]
    second = np.random.default_rng(8) if nom == "A2" else None
    m = hors_famille.simuler(d, tous[vus], mats, y[vus], c[vus], np.random.default_rng(GRAINE_BRUIT),
                             palette=palette, rng_bruit=second)
    return dict(d, m=(m / ECHELLE_RVB).astype(np.float32)), y, c


def exposes(d, tous, vus):
    """E042 : points qui ont au moins une mesure à moins de `pics.CONE` du reflet. Ne dépend d'aucune méthode."""
    if not {"drapeaux", "l", "v", "n0", "i"} <= d.keys():
        return None  # scènes jouets des tests
    s = pics.mesurer(d, (d["m"] * ECHELLE_RVB).astype(np.float32), doublement=False)
    e = np.zeros(len(tous), bool)
    e[np.flatnonzero(vus)[np.unique(s["point"][s["reflet"]])]] = True
    return e


def table_complete(d):
    return {"drapeaux", "l", "v", "n0", "i"} <= d.keys()


def lancer(objet, scenes, colorations, methodes, sortie):
    d, tous, normales, vus = donnees(objet)
    dossier = sortie / objet
    dossier.mkdir(parents=True, exist_ok=True)
    points = dossier / "points.npy"
    if points.exists() and not np.array_equal(np.load(points), tous):
        raise ValueError(f"Tirage différent de celui de {points}. Mettre l'ancien cache de côté.")
    np.save(points, tous)
    for scene in scenes:
        (dossier / scene).mkdir(exist_ok=True)
        for nom in colorations:
            chemins = {m: dossier / scene / f"{nom}_{m}.npy" for m in methodes}
            manquants = [m for m, f in chemins.items() if not f.exists()]
            expose = dossier / scene / f"expose_{nom}.npy"
            if not manquants and (expose.exists() or not table_complete(d)):
                continue
            dd, y, c = simuler(d, tous, vus, scene, nom)
            x = None if expose.exists() else exposes(dd, tous, vus)
            if x is not None:
                np.save(expose, x)
            for methode in manquants:
                debut = perf_counter()
                z, _ = bc.predire(methode, dd, tous, normales, vus, int(y.max()) + 1)
                if np.shape(z) != (len(tous),) or not np.isfinite(z).all() or np.min(z) < 0:
                    raise ValueError(f"Étiquetage incomplet pour {methode}")
                z = np.unique(z, return_inverse=True)[1].ravel()
                np.save(chemins[methode], z)
                print(objet, scene, nom, methode, "k", int(z.max() + 1), "ari matiere", round(aj.ari(y, z), 3),
                      "ari couleur", round(aj.ari(c, z), 3), f"{perf_counter() - debut:.1f} s", flush=True)


def noter(pts, scene, e, etendu=False, expose=None):
    """Un cache partiel ne donne aucun verdict pour les comparaisons manquantes."""
    y = matiere(pts, scene)
    scores = {n: aj.ari(y, z) for n, z in e.items()}
    b = {"k": {n: int(len(np.unique(z))) for n, z in e.items()},
         "ari_matiere": {n: round(v, 4) for n, v in scores.items()},
         "ari_couleur": {n: round(aj.ari(coloration(pts, n)[0], e[n]), 4) for n in ("A", "B") if n in e}}
    if all(n in e for n in COLORATIONS):
        ab, ag = aj.ari(e["A"], e["B"]), aj.ari(e["A"], e["gris"])
        b["ari_A_B"], b["ari_A_gris"] = round(ab, 4), round(ag, 4)
        k = {b["k"][n] for n in COLORATIONS}
        b["invariance"] = len(k) == 1 and min(ab, ag) >= 0.9
        b["tenu"] = b["invariance"] and (scene != "une_matiere" or k == {1})
    if expose is not None and "A" in e and len(np.unique(y)) > 1:
        x = expose
        b["part_exposee_A"] = round(float(x.mean()), 4)
        b["ari_matiere_A_exposes"] = round(aj.ari(y[x], e["A"][x]), 4) if x.any() else None
        b["ari_matiere_A_non_exposes"] = round(aj.ari(y[~x], e["A"][~x]), 4) if (~x).any() else None
        b["erreurs_A"] = {"exposes": erreurs(y, e["A"], x), "non_exposes": erreurs(y, e["A"], ~x),
                          "points_exposes": int(x.sum()), "points_non_exposes": int((~x).sum())}
    if etendu and "A" in e and "A2" in e:
        bruit = aj.ari(e["A"], e["A2"])
        b["ari_A_A2"] = round(bruit, 4)
        b["stable_bruit"] = b["k"]["A"] == b["k"]["A2"] and bruit >= 0.9
        if "tenu" in b:
            b["tenu_etendu"] = b["tenu"] and b["stable_bruit"]
            b["reussi"] = b["tenu_etendu"] and k == {len(np.unique(y))} and min(scores.values()) >= 0.9
    return b


def erreurs(y, z, partie):
    """Points mal étiquetés dans une partie, après appariement hongrois calculé sur tous les points."""
    from scipy.optimize import linear_sum_assignment

    t = np.zeros((y.max() + 1, z.max() + 1), int)
    np.add.at(t, (y, z), 1)
    lignes, colonnes = linear_sum_assignment(-t)
    vers = np.full(z.max() + 1, -1)
    vers[colonnes] = lignes
    return int((vers[z[partie]] != y[partie]).sum())


def bilan(objet, racine=SORTIE, etendu=False):
    """Nombre de matériaux, ARI entre colorations et contre la matière, critère tenu ou non, à partir du cache."""
    sortie = {}
    pts = np.load(racine / objet / "points.npy")
    noms = COLORATIONS + (("A2",) if etendu else ())
    if etendu:
        morceaux, _ = pics.decouper(pts)
    for dossier in sorted((racine / objet).iterdir()):
        scene = dossier.name
        if not dossier.is_dir() or scene not in (*PLASTIQUES, TRANSVERSE, COURBE):
            continue
        methodes = sorted({f.stem.split("_", 1)[1] for f in dossier.glob("*.npy") if not f.stem.startswith("expose_")})
        sortie[scene] = {}
        if etendu:
            sortie[scene]["position"] = {"k": int(len(np.unique(morceaux))),
                                         "ari_matiere": round(aj.ari(matiere(pts, scene), morceaux), 4)}
        for methode in methodes:
            e = {n: np.load(dossier / f"{n}_{methode}.npy") for n in noms if (dossier / f"{n}_{methode}.npy").exists()}
            expose = np.load(dossier / "expose_A.npy") if (dossier / "expose_A.npy").exists() else None
            sortie[scene][methode] = noter(pts, scene, e, etendu, expose)
    (racine / f"{objet}.json").write_text(json.dumps(sortie, indent=1, ensure_ascii=False), encoding="utf-8")
    return sortie


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objets", nargs="+", help="table MARTINE ou géométrie préparée par banc_exr")
    ap.add_argument("--methodes", nargs="+", choices=sorted({m for m, _ in bc.METHODES}.union(pics_angles.ABLATIONS, E042)),
                    default=["e027_lobes", "e031_regions", "e035_lobes", "e035_regions"])
    ap.add_argument("--etendu", action="store_true", help="E036, deuxième coupe et A2 dans runs/E036")
    ap.add_argument("--sortie", type=Path, help="dossier séparé pour le cache et le bilan d'un nouvel essai")
    ap.add_argument("--scenes", nargs="+", choices=(*PLASTIQUES, TRANSVERSE, COURBE))
    ap.add_argument("--courbe", action="store_true", help="E042, ajoute la frontière courbe aux scènes de --etendu")
    ap.add_argument("--colorations", nargs="+", choices=(*COLORATIONS, "A2"))
    ap.add_argument("--bilan", action="store_true")
    a = ap.parse_args()
    if not a.etendu and (a.courbe or {TRANSVERSE, COURBE} & set(a.scenes or []) or "A2" in (a.colorations or [])):
        ap.error("La coupe transverse et A2 demandent --etendu")
    racine = a.sortie or (SORTIE_ETENDUE if a.etendu else SORTIE)
    scenes = a.scenes or ((*PLASTIQUES, TRANSVERSE) + ((COURBE,) if a.courbe else ()) if a.etendu else tuple(PLASTIQUES))
    noms = a.colorations or ((*COLORATIONS, "A2") if a.etendu else COLORATIONS)
    for objet in a.objets:
        if not a.bilan:
            lancer(objet, scenes, noms, a.methodes, racine)
        print(json.dumps(bilan(objet, racine, a.etendu), ensure_ascii=False))
