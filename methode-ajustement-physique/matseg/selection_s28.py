"""E065. Une règle de segmentation pour toutes les tables, sans référence ni K cible."""
import numpy as np

from matseg.cohesion import base, mesurer
from matseg.contrastes import champs, diffuser, transition
from matseg.groupes_stables import diviser
from matseg.partition_ouverte import appuis, unitaire
from matseg.prolongement import graphe_surface


def separation(r, z):
    """Plus grand cosinus entre deux centres dans l'une des deux moitiés de poses."""
    groupes = np.unique(z)
    pire = -1.
    for signatures, nb in zip(r["signatures"][1:], r["comptes"][1:]):
        ok = appuis(nb)[1]
        centres = []
        for i in groupes:
            masque = ok & (z == i)
            if masque.sum() < 5:
                return None
            centres.append(signatures[masque].mean(0))
        c = unitaire(np.stack(centres))
        if len(c) > 1:
            pire = max(pire, float((c @ c.T)[np.triu_indices(len(c), 1)].max()))
    return pire


def alternatives(r, toutes=False):
    """Les branches inutilisées ne sont calculées que pour le bilan comparatif."""
    p, n = r["points"], r["normales"]
    z = base(r)
    sorties = {"e061": z}
    info = mesurer(r, z)
    cos = separation(r, z)
    info["cos_max"] = cos
    choix = "e061" if info["cohesion"] >= .85 and cos is not None and cos < .72 else None
    if len(p) < 128:
        choix = "e061"
    if choix is None or toutes:
        g = transition(p, n)
        for cle, mode, tours in (("large", "corrige", 36), ("local", "brut", 12)):
            if choix is not None and not toutes:
                break
            d = champs(r, mode)
            x, poids = diffuser(g, d, tours)
            graphe = graphe_surface(p, n, 12, "opposition") if cle == "large" and len(p) >= 2 else None
            sorties[cle], journal = diviser(x, poids, d, graphe)
            info[cle] = journal
            if choix is None and (cle == "local" or (journal and journal[0]["gain"] >= .70)):
                choix = cle
    info["choix"] = choix
    sorties["e065"] = sorties[choix]
    return sorties, info


def segmenter(points, normales, signatures, comptes):
    """Axe 0 des signatures et des comptes : toutes les poses, moitié A, moitié B."""
    n = len(points)
    if n == 0 or points.shape != (n, 3) or normales.shape != (n, 3):
        raise ValueError("Surface vide ou géométrie invalide")
    if (signatures.ndim != 3 or signatures.shape[:2] != (3, n) or comptes.ndim != 3
            or comptes.shape[:2] != (3, n) or comptes.shape[2] < 5):
        raise ValueError("Trois séries alignées de signatures et de comptes attendues")
    if not np.array_equal(comptes[0], comptes[1]+comptes[2]):
        raise ValueError("Les comptes des demi-acquisitions ne concordent pas")
    r = dict(points=points, normales=normales, signatures=signatures, comptes=comptes)
    partitions, info = alternatives(r)
    return partitions["e065"], info
