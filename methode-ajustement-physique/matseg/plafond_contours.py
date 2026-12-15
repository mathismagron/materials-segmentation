"""E045. Borne de mIoU à points sûrs figés, calculée uniquement pour la notation des cartes binaires E044."""

from pathlib import Path

import numpy as np

from matseg import bilan_contours as bilan
from matseg import controle_couleur as cc
from matseg.transfert_pics import noter

SORTIE = Path("runs/E045")


def diagnostic(y, z, sur, expose):
    """Les points sans annotation sont exclus. Les deux appariements matière-groupe sont possibles.

    Le plafond est binaire par construction (métal contre plastique). Avec la vérité en trois matières de la cafetière
    (`etape_c.verite_moka`), les points du laiton sont écartés, comme dans l'annotation géométrique d'E045.
    """
    y = np.where(y == 2, -1, y)
    avis = y >= 0
    y, z, sur, expose = (x[avis] for x in (y, z, sur, expose))
    if set(np.unique(y)) != {0, 1} or set(np.unique(z)) != {0, 1}:
        raise ValueError("Le plafond binaire demande deux matières et deux groupes sur les points annotés")
    tout = np.ones(len(y), bool)
    # Maximiser l'accord sur tous les points annotés, jamais sur une partie isolée.
    faux = (z != y) if (z == y).sum() * 2 >= len(y) else (z == y)
    parties = {"surs": sur, "exposes_douteux": expose & ~sur, "jamais_exposes": ~expose}
    plafond = max(noter(y, np.where(sur, z, cible), tout)["miou"] for cible in (y, 1 - y))
    return {"miou": noter(y, z, tout)["miou"], "plafond": plafond,
            "points": {nom: int(m.sum()) for nom, m in parties.items()},
            "erreurs": {nom: int(faux[m].sum()) for nom, m in parties.items()}}


def lire(chemin):
    with np.load(chemin / "cartes.npz") as f:
        return diagnostic(f["y"], f[bilan.BASE], f["sur"], f["expose"])


def lancer():
    SORTIE.mkdir(exist_ok=True, parents=True)
    for n in (6000, 20000):
        r = lire(bilan.SORTIE / "reel" / "moka_pot_d8" / str(n))
        bilan.ecrire(SORTIE / f"moka_pot_{n}.json", r)
        print(n, r)
    for objet in bilan.GEOMETRIES:
        dossier = bilan.SORTIE / "controle" / objet
        if not (dossier / cc.COURBE / cc.ALIGNEE / "scores.json").exists():
            continue
        r = {scene: lire(dossier / scene / "A") for scene in ("deux_matieres", cc.TRANSVERSE, cc.COURBE)}
        bilan.ecrire(SORTIE / f"{objet}.json", r)
        print(objet, r)


if __name__ == "__main__":
    lancer()
