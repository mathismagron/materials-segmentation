"""E067. Perturber les signatures et conserver les positions, normales et comptes."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.cluster.vq import kmeans2

from matseg.partition_ouverte import appuis
from matseg.selection_s28 import segmenter
from matseg.vues_s28 import SORTIE as ENTREES

SORTIE = Path("runs/E067")
NOMS = ("moka_pot_d8", "sneakers_d4")
GRAINES = range(6701, 6706)


def permutation(comptes, graine):
    rng = np.random.default_rng(graine)
    strates = sum((1 << j)*appuis(nb)[1] for j, nb in enumerate(comptes))
    couverture = comptes[0, :, :5].sum(1)
    indices = np.arange(len(strates))
    for k in np.unique(strates):
        ids = np.flatnonzero(strates == k)
        ordre = ids[np.lexsort((rng.random(len(ids)), couverture[ids]))]
        for i in range(0, len(ordre), 64):
            bloc = ordre[i:i+64]
            indices[bloc] = rng.permutation(bloc)
    return indices


def produire():
    SORTIE.mkdir(exist_ok=False)
    for nom in NOMS:
        with np.load(ENTREES/"reserve"/f"{nom}.npz") as r, np.load(f"runs/E065/reserve/{nom}.npz") as a:
            p, n, z, nb = (r[k] for k in ("points", "normales", "signatures", "comptes"))
            np.testing.assert_array_equal(p, a["points"])
            original = a["e065"]
            lignes = dict(points=p, ids=r["ids"], original=original)
            for graine in GRAINES:
                indices = permutation(nb, graine)
                lignes[f"permutation_{graine}"] = segmenter(p, n, z[:, indices], nb)[0]
                lignes[f"position_{graine}"] = kmeans2(p, len(np.unique(original)), minit="++",
                                                        seed=graine, missing="raise")[1]
                print(nom, graine, flush=True)
            np.savez_compressed(SORTIE/f"{nom}.npz", **lignes)


def noter():
    from matseg.evaluer_s28 import score
    from matseg.explorer_s28 import references
    bilan = {}
    for nom in NOMS:
        with np.load(SORTIE/f"{nom}.npz") as f:
            for objet, y in references(nom, f["points"], f["ids"]).items():
                bilan[objet] = {m: score(y, f[m]) for m in f.files if m not in ("points", "ids")}
                for prefixe in ("original", "permutation", "position"):
                    lignes = [v for k, v in bilan[objet].items() if k.startswith(prefixe)]
                    print(objet, prefixe, [v["k"] for v in lignes],
                          np.mean([[v["miou"], v["ari"], v["miou_sym"]] for v in lignes], axis=0))
    (SORTIE/"bilan.json").write_text(json.dumps(bilan, indent=2, allow_nan=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["predire", "noter"])
    (produire if ap.parse_args().action == "predire" else noter)()
