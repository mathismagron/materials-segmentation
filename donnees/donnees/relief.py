"""Relief fin de la surface d'un scan, sans aucune photo : ce qui distingue un tissu, un film lisse et une surface duveteuse.

    python -m donnees.relief sneakers --tier d4

Pour chaque cellule (`cellules.py`), en unités du maillage :

- `grain` : dispersion des normales des faces à l'intérieur de la cellule, de 0 (lisse) à 1. Relief plus fin qu'une cellule.
- `rugosite` : écart type de la distance au plan local, dans un rayon donné. Un petit rayon voit les fils, un grand voit les mailles.
- `sens` : 0 si le relief est le même dans toutes les directions, vers 1 si ce sont des côtes ou des rayures.

Le bruit du scanner fixe un plancher : comparer à une zone lisse du même objet. Une cellule moyenne la hauteur, donc un relief à
peine plus grand qu'elle est un peu sous-estimé.
"""

import argparse
import json

import numpy as np

from . import cellules, commun

VERSION = 1
VOISINS = 60  # voisines gardées par cellule, tirées au hasard si le rayon en contient plus


def grain(sommets, faces, cellule, n):
    """1 moins la longueur de la normale moyenne des faces de chaque cellule."""
    somme, aire = np.zeros((n, 3)), np.zeros(n)
    for debut in range(0, len(faces), cellules.BLOC):
        ids = np.asarray(cellule[debut:debut + cellules.BLOC])
        a, b, c = sommets[faces[debut:debut + cellules.BLOC]].transpose(1, 0, 2)
        croix = np.cross(b - a, c - a) / 2
        aire += np.bincount(ids, np.linalg.norm(croix, axis=1), n)
        for i in range(3):
            somme[:, i] += np.bincount(ids, croix[:, i], n)
    return (1 - np.linalg.norm(somme, axis=1) / np.maximum(aire, 1e-30)).astype(np.float32)


def rugosite(position, normale, rayon, taille, bloc=100_000):
    """Écart type au plan local dans `rayon`, et sens privilégié du relief. NaN si trop peu de voisines."""
    from scipy.spatial import cKDTree

    etendue = float(np.ptp(position, axis=0).max())
    if rayon > etendue / 2:
        raise ValueError(f"rayon {rayon:g} trop grand pour un objet de {etendue:.3g} : donner des rayons dans l'unité du maillage")
    attendues = np.pi * rayon**2 / taille**2
    hasard = np.random.default_rng(0)
    choix = np.arange(len(position)) if attendues <= VOISINS else hasard.permutation(len(position))[: int(len(position) * VOISINS / attendues)]
    arbre = cKDTree(position[choix])
    ecart, sens = np.full(len(position), np.nan, np.float32), np.full(len(position), np.nan, np.float32)
    for debut in range(0, len(position), bloc):
        tranche = slice(debut, debut + bloc)
        d, i = arbre.query(position[tranche], k=VOISINS + 20, distance_upper_bound=rayon, workers=-1)
        ok = np.isfinite(d)
        i[~ok] = 0
        i = choix[i]
        ok &= np.einsum("ijk,ik->ij", normale[i], normale[tranche]) > 0.2
        nombre = ok.sum(1)
        p = (position[i] - position[tranche, None]) * ok[..., None]
        p -= (p.sum(1) / np.maximum(nombre, 1)[:, None])[:, None] * ok[..., None]
        valeurs, vecteurs = np.linalg.eigh(np.einsum("ijk,ijl->ikl", p, p) / np.maximum(nombre, 1)[:, None, None])
        hauteur = np.einsum("ijk,ik->ij", p, vecteurs[:, :, 0])
        # Sens : une surface ondulée dans un seul sens a des normales étalées sur une ligne.
        n = normale[i] * ok[..., None]
        dans_plan = np.stack([np.einsum("ijk,ik->ij", n, vecteurs[:, :, c]) for c in (1, 2)], -1)
        dans_plan -= (dans_plan.sum(1) / np.maximum(nombre, 1)[:, None])[:, None] * ok[..., None]
        v = np.linalg.eigvalsh(np.einsum("ijk,ijl->ikl", dans_plan, dans_plan))
        bon = nombre >= 12
        ecart[tranche] = np.where(bon, np.sqrt((hauteur**2).sum(1) / np.maximum(nombre, 1)), np.nan)
        sens[tranche] = np.where(bon, (v[:, 1] - v[:, 0]) / np.maximum(v[:, 1] + v[:, 0], 1e-12), np.nan)
        del valeurs
    return ecart, sens


def mesurer(jeu, objet, tier="d8", rayons=(1.0, 2.5)):
    """{"grain", "rugosite_<rayon>", "sens_<rayon>"} par cellule. Gardé avec le cache des cellules."""
    surface = cellules.ouvrir(jeu, objet, tier)
    fichier = surface.dossier / "relief.npz"
    marque = f"{VERSION}_{json.loads((surface.dossier / 'pret.json').read_text())['empreinte']}_{len(surface)}_{rayons}"
    if fichier.exists():
        with np.load(fichier) as z:
            if str(z["marque"]) == marque:
                return {k: z[k] for k in z.files if k != "marque"}
    maillage = surface.obj.maillage
    sortie = {"grain": grain(np.asarray(maillage.vertices), np.asarray(maillage.faces), surface.face_cellule, len(surface))}
    del surface.obj.__dict__["maillage"], maillage
    for rayon in rayons:
        sortie[f"rugosite_{rayon:g}"], sortie[f"sens_{rayon:g}"] = rugosite(surface.position, surface.normale, rayon, surface.taille)
    commun.remplacer(fichier, lambda f: np.savez(f, marque=marque, **sortie))
    return sortie


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("objet")
    parser.add_argument("--jeu", default="martine")
    parser.add_argument("--tier", default="d8")
    parser.add_argument("--rayons", type=float, nargs="+", default=[1.0, 2.5], help="dans l'unité du maillage")
    args = parser.parse_args()
    for nom, v in mesurer(args.jeu, args.objet, args.tier, tuple(args.rayons)).items():
        print(f"{nom:14} centiles 5, 50, 95 : {np.nanpercentile(v, [5, 50, 95]).round(4)}")


if __name__ == "__main__":
    main()
