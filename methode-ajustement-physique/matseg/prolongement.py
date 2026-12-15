"""E038. Mesurer l'effet de la propagation sans recalculer la photométrie d'E016.

    python -m matseg.prolongement s04_facettes s05_rock

Lit les quatre prédictions d'E016 par scène dans runs/E036 et le masque des points vus de la table.
Les étiquettes des points vus restent identiques. La vérité n'intervient que dans la notation.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.sparse.csgraph import connected_components, dijkstra, laplacian
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

from matseg import ajustement as aj
from matseg import banc_exr, chaine
from matseg import controle_couleur as cc

SORTIE = Path("runs/E038")
ESSAIS = (*cc.COLORATIONS, "A2")


def graphe_surface(points, normales, voisins, surface):
    """E061c. Les arêtes entre deux feuillets opposés ont une faible conductance."""
    g = aj.graphe_voisins(points, min(voisins, len(points)-1)).tocoo()
    cos = (normales[g.row]*normales[g.col]).sum(1).clip(-1, 1)
    if surface == "distance":
        d = np.linalg.norm(points[g.row]-points[g.col], axis=1)
        g.data = d*np.exp(4*(1-cos))
    elif surface == "opposition":
        g.data = np.exp(8*np.minimum(cos, 0))
    elif surface == "courbure":
        g.data = np.exp(-4*(1-cos))
    else:
        raise ValueError(surface)
    return g.tocsr()


def prolonger(points, vus, z, harmonique=True, *, normales=None, voisins=chaine.VOISINS, surface=None):
    """Propage les classes des points vus, même sur une composante sans observation directe."""
    if not vus.any():
        raise ValueError("Aucun point vu pour initialiser le prolongement")
    resultat = z.copy()
    if vus.all():
        return resultat
    # L'ordre de première apparition rend aussi le départage des ex aequo indépendant des noms.
    classes, premier = np.unique(z[vus], return_index=True)
    classes = classes[premier.argsort()]
    if len(classes) == 1:
        resultat[~vus] = classes[0]
        return resultat

    repli = ~vus
    if harmonique:
        if surface is None:
            graphe = aj.graphe_voisins(points, min(voisins, len(points) - 1), normales=normales)
        else:
            graphe = graphe_surface(points, normales, voisins, surface)
        _, composante = connected_components(graphe, directed=False)
        relie = np.isin(composante, composante[vus])
        repli = ~relie
        libre = relie & ~vus
        if libre.any() and surface == "distance":
            _, _, source = dijkstra(graphe, indices=np.flatnonzero(vus), min_only=True, return_predecessors=True)
            resultat[libre] = z[source[libre]]
        elif libre.any():
            # L_uu X = -L_uv Y. Toute composante du système touche au moins un point fixé.
            l = laplacian(graphe).tocsr()[libre]
            conditions = (z[vus, None] == classes).astype(float)
            poids = spsolve(l[:, libre], -(l[:, vus] @ conditions))
            # Éviter qu'une erreur d'arrondi de la résolution départage des poids égaux.
            maximum = np.isclose(poids, poids.max(axis=1, keepdims=True), rtol=0, atol=1e-12)
            resultat[libre] = classes[maximum.argmax(axis=1)]
    if repli.any():
        voisin = cKDTree(points[vus]).query(points[repli])[1]
        resultat[repli] = z[vus][voisin]
    return resultat


def changements(a, b, vus):
    """Appariement appris sur les points vus seulement, puis désaccords dans les deux zones."""
    a = np.unique(a, return_inverse=True)[1]
    b = np.unique(b, return_inverse=True)[1]
    k = max(a.max(), b.max()) + 1
    effectifs = np.zeros((k, k), int)
    np.add.at(effectifs, (b[vus], a[vus]), 1)
    _, permutation = linear_sum_assignment(-effectifs)
    different = a != permutation[b]
    return {"vus": int(different[vus].sum()), "non_vus": int(different[~vus].sum())}


def analyser(points, vus, scene, predictions):
    y = cc.matiere(points, scene)
    bilan = {}
    for mode in ("e016", "proche", "harmonique"):
        e = predictions if mode == "e016" else {
            n: prolonger(points, vus, z, harmonique=mode == "harmonique") for n, z in predictions.items()
        }
        b = cc.noter(points, scene, e, etendu=True)
        b["ari_matiere_vus"] = {n: round(aj.ari(y[vus], z[vus]), 4) for n, z in e.items()}
        b["changements_A_B"] = changements(e["A"], e["B"], vus)
        bilan[mode] = b
    return bilan


def lancer(objet):
    dossier = cc.SORTIE_ETENDUE / objet
    points = np.load(dossier / "points.npy")
    if objet in banc_exr.NOMS + banc_exr.GEOMETRIES_CONTROLE:
        with np.load(banc_exr.DOSSIER / objet / "mesures.npz") as table:
            p, vus = table["p"], table["vus"]
    else:
        _, p, _, vus = cc.donnees(objet)
    if not np.array_equal(points, p):
        raise ValueError(f"Tirages incompatibles pour {objet}")
    sortie = {"points": len(points), "vus": int(vus.sum()), "scenes": {}}
    for scene in (*cc.PLASTIQUES, cc.TRANSVERSE):
        e = {n: np.load(dossier / scene / f"{n}_e016.npy") for n in ESSAIS}
        resultat = analyser(points, vus, scene, e)
        sortie["scenes"][scene] = resultat
        for mode, b in resultat.items():
            print(objet, scene, mode, "ARI min", min(b["ari_matiere"].values()), "ARI A-B", b["ari_A_B"],
                  "changements", b["changements_A_B"], "réussite", b["reussi"])
    SORTIE.mkdir(parents=True, exist_ok=True)
    (SORTIE / f"{objet}.json").write_text(json.dumps(sortie, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objets", nargs="+")
    for objet in ap.parse_args().objets:
        lancer(objet)
