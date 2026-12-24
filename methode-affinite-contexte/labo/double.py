"""Une seule lecture pour plusieurs décisions : la sur-découpe et le rattachement viennent de la lecture à 176 cellules, seule la fusion des
régions change. python -m labo.double <dossier> <jeu> <réseau[+propre]> <cas>... Écrit `<dossier>/<variante>_<jeu>/<cas>.npz`.

Variantes : `seul` (version actuelle, décalage 0,5), `seul1` (témoin au décalage 1,0), `deux` (E044, décalage 0,5)."""

import sys
import time

from labo.version import *

VARIANTES = {"seul": (SEUL, 0.5), "seul1": (SEUL, 1.0), "deux": (GROS, 0.5)}


def decisions(niv, mini):
    """Région de chaque appui, et groupe de chaque région pour chaque variante."""
    S1, s, e = melanger(niv, SEUL), {}, None
    for nom, (fusion_, d) in VARIANTES.items():
        e, (s[nom],) = deux_matrices(S1, melanger(niv, fusion_), mini, [d])
    return e, s


if __name__ == "__main__":
    dossier, jeu, qui, *noms = sys.argv[1:]
    nom_poids, _, propre = qui.partition("+")
    res, d = reseau(nom_poids), RUNS / dossier
    for nom in noms or TOUS + [c for c in CALAGE if c not in TOUS] + ["paire"]:
        sorties = {v: d / f"{v}_{jeu}" / f"{nom}.npz" for v in VARIANTES}
        if all(f.exists() for f in sorties.values()):
            continue
        t = time.time()
        r, objet = raster_du_cas(nom, propre == "propre")
        n = int((r.masque > 0).sum())
        ls = lectures(res, r, int(jeu), ["entier", "gros"])
        ia = appuis(n)
        la = aux_appuis(ls, ia)
        regions, groupes = decisions(par_niveau(la, len(ia)), appuis_min(len(ia), n))
        toutes = rattacher(ls, la, n, regions, SEUL)
        garder(d / f"lectures_{jeu}" / f"{nom}.pt", la, ia, n)
        for v, f in sorties.items():
            f.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(f, e=nettoyer(groupes[v][toutes], r.masque).astype(np.uint8), objet=np.zeros(0) if objet is None else objet.numpy(),
                                reglage=json.dumps({"reseau": qui, "variante": v, "jeu": int(jeu)}))
        print(nom, "K", {v: int(g[toutes].max() + 1) for v, g in groupes.items()}, f"{time.time() - t:.0f} s", flush=True)
