"""E062d. Comparaison à distance spatiale appariée, uniquement pour la notation."""
import json

import numpy as np

from matseg.acquisitions_s27 import chemin
from matseg.controle_couleur import TRANSVERSE, matiere
from matseg.controle_nombre import SORTIE
from matseg.etape_c import verite_moka
from matseg.evaluer_modes import entrees
from matseg.partition_ouverte import appuis, unitaire, voisinage
from matseg.sources import labels_martine


def apparier(i, p, y, diagonale, rng):
    d = np.linalg.norm(p-p[i], axis=1)
    positifs = np.flatnonzero((y == y[i]) & (d > .05*diagonale))
    autres = np.flatnonzero(y != y[i])
    if not len(positifs) or not len(autres):
        return None
    a = rng.choice(positifs, 32, replace=True)
    ordre = autres[np.argsort(d[autres])]
    j = np.searchsorted(d[ordre], d[a])
    bas, haut = ordre[(j-1).clip(min=0)], ordre[j.clip(max=len(ordre)-1)]
    b = np.where(abs(d[bas]-d[a]) <= abs(d[haut]-d[a]), bas, haut)
    ok = abs(d[b]-d[a]) <= .01*diagonale
    return (a[ok], b[ok]) if ok.any() else None


def mesure(p, n, z, comptes, y):
    _, expose, retenu = appuis(comptes)
    np.testing.assert_array_equal(expose, retenu)
    _, prop = voisinage(p, n, z, expose)
    diagonale = np.linalg.norm(np.ptp(p, axis=0))
    m = expose & (y >= 0)
    vecteurs = [unitaire(x.astype(float)) for x in (z[m], prop[y[expose] >= 0], n[m])]
    p, y = p[m].astype(float), y[m]
    rng = np.random.default_rng(624)
    scores = np.full((len(y), len(vecteurs)), np.nan)
    for i in range(len(p)):
        paire = apparier(i, p, y, diagonale, rng)
        if paire is None:
            continue
        a, b = paire
        for j, v in enumerate(vecteurs):
            ecart = (v[a]-v[b]) @ v[i]
            scores[i, j] = (.5+.5*np.sign(ecart)).mean()
    ok = np.isfinite(scores).all(axis=1)
    if not ok.any():
        raise ValueError("Aucune comparaison appariée")
    moyennes = [scores[ok & (y == k)].mean(0) for k in np.unique(y[ok])]
    return dict(appuis=len(y), ancres=int(ok.sum()), matieres=len(np.unique(y)),
                comparees=len(moyennes), **dict(zip(("brutes", "lissees", "normales"), np.mean(moyennes, axis=0))))


def main():
    archives = {o: chemin(o, TRANSVERSE, "A") for o in ("lego_d8", "rock_d8", "moka_pot_d8")}
    archives.update(moka_6000=entrees("developpement")["moka_6000"], **entrees("photos"))
    bilan = {}
    for nom, chemin_archive in archives.items():
        with np.load(chemin_archive) as r:
            p = r["points"]
            if nom == "moka_6000":
                y = verite_moka(p, "labels_2")
            elif nom == "sneakers":
                y, fiche = labels_martine(nom, "d4", p)
                if y is None or fiche["version"] != 1:
                    raise ValueError("Annotation sneakers version 1 attendue")
            else:
                y = matiere(p, TRANSVERSE)
            bilan[nom] = mesure(p, r["normales"], r["signatures"], r["comptes"], y)
    (SORTIE/"classement.json").write_text(json.dumps(bilan, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
