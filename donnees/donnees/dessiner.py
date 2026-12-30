"""Pose un dessin fait sur plusieurs photos sur la surface, et dit où deux photos se contredisent.

    python -m donnees.dessiner obj_13_mushroom dessin.json --jeu openillumination

`dessin.json` contient `{"dessin": {"3": [formes], "7": [...]}}`, une liste de formes par pose (`contours.carte`). Écrit `dessin.npy`, le
numéro de zone de chaque cellule de la surface, que `python -m donnees.regarder ... --zones dessin.npy` montre dans n'importe quelle pose, même
non dessinée. C'est le bon contrôle : un contour juste sur sa photo et faux ailleurs déborde, ou l'objet est mal aligné.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from . import cellules, contours

DE_FACE = 0.35  # cosinus minimal pour qu'une photo ait son mot à dire dans les désaccords


def lire(chemin):
    contenu = json.loads(Path(chemin).read_text(encoding="utf-8"))
    return contenu.get("dessin", contenu)


def noms_zones(dessin):
    return sorted({f["zone"] for formes in dessin.values() for f in formes})


def avis(surface, dessin, noms):
    """Zone que chaque pose dessinée donne à chaque cellule, 0 si elle ne la voit pas de face ou ne dit rien."""
    sortie = {}
    for k, formes in dessin.items():
        k = int(k)
        image = contours.carte(surface.obj.masque(k)[surface.zone(k)], formes, noms)
        ids, v, u = surface.visibles(k)
        vers = surface.obj.C[k] - surface.position[ids]
        cos = np.einsum("ij,ij->i", vers, surface.normale[ids]) / np.linalg.norm(vers, axis=1)
        dit = np.zeros(len(surface), np.uint8)
        ok = cos > DE_FACE
        dit[ids[ok]] = image[v[ok], u[ok]]
        sortie[k] = dit
    return sortie


def desaccords(surface, dessin, noms, minimum=4.0):
    """Taches (aire en unités du maillage au carré, poses, zones, pixel dans la première pose) où deux poses disent autre chose."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    dits, liste = avis(surface, dessin, noms), []
    lien_a, lien_b = contours.voisines(surface)
    poses = sorted(dits)
    vus = np.zeros(len(surface), np.int16)
    for k in poses:
        vus += dits[k] > 0
    faux = np.zeros(len(surface), bool)
    for i, a in enumerate(poses):
        for b in poses[i + 1:]:
            differe = (dits[a] > 0) & (dits[b] > 0) & (dits[a] != dits[b])
            faux |= differe
            if surface.aire[differe].sum() < minimum:
                continue
            couple = np.where(differe, dits[a].astype(np.int64) * 256 + dits[b], 0)
            ids = np.flatnonzero(differe)
            rang = np.full(len(surface), -1)
            rang[ids] = np.arange(len(ids))
            garde = differe[lien_a] & (couple[lien_a] == couple[lien_b])
            n = len(ids)
            tache = connected_components(coo_matrix((np.ones(garde.sum()), (rang[lien_a[garde]], rang[lien_b[garde]])), (n, n)), directed=False)[1]
            aires = np.bincount(tache, surface.aire[ids])
            for t in np.flatnonzero(aires >= minimum):
                ici = ids[tache == t]
                milieu = ici[np.argmin(np.linalg.norm(surface.position[ici] - surface.position[ici].mean(0), axis=1))]
                pixels = []
                for k in (a, b):
                    v, u, _ = surface.obj.projeter(k, surface.position[milieu][None])
                    pixels.append((round(float(u[0])) - surface.zone(k)[1].start, round(float(v[0])) - surface.zone(k)[0].start))
                liste.append((float(aires[t]), (a, b), (noms[dits[a][milieu] - 1], noms[dits[b][milieu] - 1]), pixels))
    deux = vus >= 2
    return sorted(liste, key=lambda x: -x[0]), float(surface.aire[faux].sum() / max(surface.aire[deux].sum(), 1e-9))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("objet")
    p.add_argument("dessin", type=Path)
    p.add_argument("--jeu", default="martine")
    p.add_argument("--tier", default="d8")
    a = p.parse_args()
    surface, dessin = cellules.ouvrir(a.jeu, a.objet, a.tier), lire(a.dessin)
    noms = noms_zones(dessin)
    zone = contours.poser(surface, dessin, noms)
    np.save(a.dessin.with_suffix(".npy"), zone)
    aires = np.bincount(zone, surface.aire, len(noms) + 1) / surface.aire.sum()
    print(f"non dessiné : {100 * aires[0]:.1f} % de la surface (dessous et fond compris)")
    for i, nom in enumerate(noms):
        print(f"{i + 1:3} {nom:32} {100 * aires[i + 1]:6.2f} %")
    liste, part = desaccords(surface, dessin, noms)
    print(f"désaccord entre deux poses : {100 * part:.1f} % de ce que deux poses voient de face. Les plus grands :")
    for aire, poses, zones, pixels in liste[:25]:
        print(f"  {aire:7.0f} mm2, pose {poses[0]} {pixels[0]} dit {zones[0]}, pose {poses[1]} {pixels[1]} dit {zones[1]}")


if __name__ == "__main__":
    main()
