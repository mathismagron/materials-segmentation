"""E060. Croisement des observations et des centres à géométrie constante."""
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

from matseg.acquisitions_s27 import DEVELOPPEMENT, PEINTURES, RACINE, chemin
from matseg.ajustement import ari
from matseg.partition_ouverte import appuis, modes, voisinage, votes


def lire(objet, scene):
    signatures = []
    for peinture in PEINTURES:
        with np.load(chemin(objet, scene, peinture)) as r:
            if not signatures:
                p, n, nb = r["points"], r["normales"], r["comptes"]
            else:
                for k, attendu in (("points", p), ("normales", n), ("comptes", nb)):
                    np.testing.assert_array_equal(r[k], attendu)
            signatures.append(r["signatures"])
    return p, n, nb, np.stack(signatures)


def croiser(p, n, nb, signatures):
    """Première dimension des sorties : observation. Deuxième : source des centres."""
    vu, _, appui = appuis(nb)
    if not appui.any():
        raise ValueError("Aucun appui pour la comparaison")
    contextes = [voisinage(p, n, z, appui) for z in signatures]
    centres = [modes(prop) for _, prop in contextes]
    labels = np.array([[votes(z, vu, appui, *contexte, c).argmax(1) for c in centres]
                       for z, contexte in zip(signatures, contextes)])
    bruts = np.array([[(z @ c.T).argmax(1) for c in centres] for z in signatures])
    return labels, bruts, centres


def comparer(a, b):
    """Accord de partition et erreurs après permutation optimale des étiquettes."""
    if len(a) < 2:
        return None
    t = np.zeros((int(a.max())+1, int(b.max())+1), int)
    np.add.at(t, (a, b), 1)
    i, j = linear_sum_assignment(-t)
    return dict(ari=ari(a, b), ecarts=int(len(a)-t[i, j].sum()))


def bilan(p, nb, z, labels, bruts, scene):
    from matseg.controle_couleur import matiere

    y = matiere(p, scene)
    vu, _, appui = appuis(nb)
    a, b, gris, bruit = [PEINTURES.index(k) for k in ("A", "B", "gris", "A2")]
    r = dict(k=[len(np.unique(labels[i, i])) for i in range(len(labels))],
             ari_matiere=[[ari(y, v) for v in ligne] for ligne in labels])
    for nom, m in (("tous", np.ones(len(y), bool)), ("appuis", appui), ("autres", ~appui)):
        l, brut = labels[:, :, m], bruts[:, :, m]
        groupe = dict(n=int(m.sum()), libres=comparer(l[a, a], l[b, b]),
                      bruit=comparer(l[a, a], l[bruit, bruit]),
                      bruit_fixe=comparer(l[a, gris], l[bruit, gris]))
        for i, peinture in enumerate(PEINTURES):
            groupe[peinture] = dict(centres_fixes=comparer(l[a, i], l[b, i]),
                                     observations_fixes=comparer(l[i, a], l[i, b]),
                                     bascules=int((l[a, i] != l[b, i]).sum()))
        r[nom] = groupe
        if (vu & m).any():
            u, v = z[a, vu & m], z[b, vu & m]
            groupe["distance_cosinus"] = float(np.mean(1-(u*v).sum(1)))
            groupe["brut_gris"] = comparer(brut[a, gris, vu[m]], brut[b, gris, vu[m]])
    return r


def main():
    dossier = RACINE/"croisement"
    dossier.mkdir(exist_ok=False)
    for objet, scene in DEVELOPPEMENT:
        p, n, nb, z = lire(objet, scene)
        labels, bruts, centres = croiser(p, n, nb, z)
        np.savez_compressed(dossier/f"{objet}_{scene}.npz", labels=labels, bruts=bruts,
                            **{f"centres_{k}": c for k, c in zip(PEINTURES, centres)})
    resultats = {}
    for objet, scene in DEVELOPPEMENT:
        p, _, nb, z = lire(objet, scene)
        with np.load(dossier/f"{objet}_{scene}.npz") as r:
            labels = r["labels"]
            for i, peinture in enumerate(PEINTURES):
                if peinture == "A2":
                    continue
                with np.load(Path("runs/E059/couleur")/f"{objet}_{scene}_{peinture}.npz") as ancien:
                    np.testing.assert_array_equal(ancien["points"], p)
                    np.testing.assert_array_equal(ancien["base"], labels[i, i])
            resultats[f"{objet}/{scene}"] = bilan(p, nb, z, labels, r["bruts"], scene)
    (dossier/"bilan.json").write_text(json.dumps(resultats, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
