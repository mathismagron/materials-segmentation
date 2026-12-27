"""Log-cote moyenne par couple de matières, pour un ou plusieurs avis (`<dossier>/<cas>__0.npz`, clé `tete` ou `z`, et `biais`). Lit la vérité : développement seulement.

    python -m labo.reel.cotes <rasters> nom=<dossier> [...] [--objets minotaur,Shoe]
"""

import argparse
from pathlib import Path

import numpy as np
import torch


def verite_de(cas, d):
    """Matière de chaque cellule (−1 : incertaine) et noms, pour un objet annoté ou un objet mesuré de Bonn 2012."""
    import json

    from PIL import Image

    from labo.posterieur import verite
    from labo.visuel import verite_cellules

    if cas[0] == "d" and cas[1:3].isdigit():  # `dev2-affinite`
        B, o = Path.home() / "donnees/dev2-affinite", cas.rsplit("_", 3)[0]
    elif cas.split("_")[0] in ("Shoe", "Moulage"):
        B, o = Path.home() / "donnees/bonn2012", cas.split("_")[0]
    else:
        return verite(cas, d)
    pose = int(cas.rsplit("_", 2)[1][1:])
    noms = {m.get("id", i): m["nom"] for i, m in enumerate(json.loads((B / o / "verite" / "materiaux.json").read_text(encoding="utf-8"))["materiaux"], 1)}
    f = B / o / "verite" / "d8" / f"pose_{pose:02d}" / "materiau.png"
    e = verite_cellules(np.asarray(Image.open(f)), d["place"]["forme"], d["place"]["origine"], np.sort(d["place"]["cellules"]))
    return np.where((e > 0) & (e < 255), e, -1), ["", *(noms.get(i, "") for i in range(1, max(noms) + 1))]


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rasters", type=Path)
    p.add_argument("avis", nargs="+")
    p.add_argument("--objets", default="minotaur,buddha,moka_pot,Shoe,Moulage")
    p.add_argument("--n", type=int, default=400)
    a = p.parse_args()
    avis = dict(x.split("=", 1) for x in a.avis)
    for o in a.objets.split(","):
        T, alea = {}, np.random.default_rng(0)
        for f in sorted(a.rasters.glob(f"{o}_*__0.pt")):
            d = torch.load(f, weights_only=False)
            e, noms = verite_de(f.stem.rsplit("__", 1)[0], d)
            tirees = {m: alea.choice(np.flatnonzero(e == m), min(a.n, int((e == m).sum())), False) for m in np.unique(e[e > 0]) if (e == m).sum() >= 50}
            for nom, dossier in avis.items():
                if not (Path(dossier) / f"{f.stem}.npz").exists():
                    continue
                with np.load(Path(dossier) / f"{f.stem}.npz") as z:
                    v, b = torch.from_numpy(z["tete" if "tete" in z.files else "z"].astype(np.float32)), float(z["biais"])
                for m in tirees:
                    for k in tirees:
                        if m <= k:
                            T.setdefault((m, k), {}).setdefault(nom, []).append(float((b - torch.cdist(v[tirees[m]], v[tirees[k]]) ** 2).mean()))
        print(f"== {o:38s}" + "".join(f"{n:>12s}" for n in avis))
        for (m, k), r in sorted(T.items()):
            print(f"{noms[m][:18]:>18s} | {noms[k][:18]:18s}" + "".join(f"{np.mean(r[n]):12.1f}" if n in r else f"{'':12s}" for n in avis))


if __name__ == "__main__":
    principal()
