"""La version candidate, à toutes les cellules : trois niveaux de lecture, tuiles réservées aux pièces fines (E045).

python -m labo.finale <dossier> <jeu> <réseau> <cas>... Écrit `<dossier>/<cas>.npz` (étiquette par cellule) et `<dossier>/cartes/<cas>__v8.npz`
(carte entière, au format de `prediction.py`). Aucune vérité n'est lue."""

import sys
import time

from labo.epaisseur import *
from labo.version import PAIRE, cache, json, nettoyer, raster_du_cas, rattacher
from affinite_contexte.garde import GARDE_VERITE
from affinite_contexte.prediction import image_entiere


def segmenter(res, r, jeu, decalage=0.5):
    n = int((r.masque > 0).sum())
    m = r.masque.numpy() > 0
    ls = lectures(res, r, jeu)
    ia = appuis(n)
    la = aux_appuis(ls, ia)
    niv = par_niveau(la, len(ia))
    e, (g,), _ = par_epaisseur(niv, np.argwhere(m)[ia], m, max(1, -(-max(m.shape) // COTE)), appuis_min(len(ia), n), [decalage])
    return nettoyer(g[rattacher(ls, la, n, e, U_REGIONS)], r.masque), (la, ia, n)


if __name__ == "__main__":
    dossier, jeu, nom_poids, *noms = sys.argv[1:]
    res, d = reseau(nom_poids), RUNS / dossier
    (d / "cartes").mkdir(parents=True, exist_ok=True)
    with GARDE_VERITE:
        for nom in noms or TOUS + [c for c in CALAGE if c not in TOUS] + ["paire"]:
            f = d / f"{nom}.npz"
            if f.exists():
                continue
            t = time.time()
            r, objet = raster_du_cas(nom, False)
            e, (la, ia, n) = segmenter(res, r, int(jeu))
            garder(d / "lectures" / f"{nom}.pt", la, ia, n)
            if nom != "paire":
                np.savez_compressed(d / "cartes" / f"{nom}__v8.npz", carte=image_entiere(cache(nom), e.astype(np.uint8)),
                                    origine=json.dumps({"poids": nom_poids, "lecture": "e045", "jeu": int(jeu)}))
            np.savez_compressed(f, e=e.astype(np.uint8), objet=np.zeros(0) if objet is None else objet.numpy())
            print(nom, "K", e.max() + 1, f"{time.time() - t:.0f} s", flush=True)
    assert GARDE_VERITE.verite_open_count == 0
