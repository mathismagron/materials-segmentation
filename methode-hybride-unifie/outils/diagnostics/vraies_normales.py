"""Lance `banc_poses` en donnant à la chaîne les vraies normales de la pose cible (essais N, DN et DNU d'E018).

Diagnostic seulement. `python outils/diagnostics/vraies_normales.py NORMALES.npz predire <options de banc_poses>`, où `NORMALES.npz`
vient de `rendu_direct.py`. Une seule scène et une seule pose cible par lancement.
"""

import sys

import numpy as np
from scipy.spatial import cKDTree

from hybride_unifie import banc_poses, cache, fusion
from hybride_unifie.gnn import photometrie


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    z = np.load(sys.argv[1])
    arbre, vraies = cKDTree(z["points"]), z["normales"].astype(float)

    def remplacer(_maillage, points, n_geo, *_, **__):
        d, i = arbre.query(points)
        sortie = np.asarray(n_geo, dtype=float).copy()
        ok = (d < 0.3) & ((vraies[i] * sortie).sum(1) > 0.2)
        sortie[ok] = vraies[i[ok]]
        return sortie

    photometrie.lisser_normales_aretes = cache.lisser_normales_aretes = fusion._lisser_normales_local = remplacer
    sys.argv = [sys.argv[0], *sys.argv[2:]]
    banc_poses.main()


if __name__ == "__main__":
    main()
