"""E058 : les prédictions de `reel` sur `moka_pot`, notées contre trois vérités sur les mêmes points.

- `geometrique` : l'annotation approximative d'`etape_c.annoter_moka` (2 matières, celle d'E029 à E047)
- `labels_2` : les labels relus, laiton sans avis, comme la soupape dans l'annotation géométrique depuis le 2026-12-13
- `labels_3` : les labels relus en 3 matières, la vérité de `reel` depuis le 2026-12-14

Lit les étiquettes et les points déjà écrits par `matseg.reel moka_pot_d8`, ne prédit rien.

    uv run python -m matseg.verites_moka            # runs/E029_reel/moka_pot_d8/verites.json
"""

import json

import numpy as np

from matseg import banc_cluster as bc
from matseg import etape_c
from matseg.reel import SORTIE
from matseg.sources import labels_martine

CAS = "moka_pot_d8"


def verites(tous):
    """Les trois vérités, matières numérotées 0 métal, 1 plastique noir, 2 laiton, -1 sans avis."""
    y3, fiche = labels_martine("moka_pot", "d8", tous)
    noms = [m["nom"] for m in fiche["materiaux"]]
    if noms != ["aluminium", "plastique_noir", "laiton"]:
        raise ValueError(f"Matières inattendues : {noms}")
    return {"geometrique": etape_c.annoter_moka(tous), "labels_2": np.where(y3 == 2, -1, y3), "labels_3": y3}


def noter(y, z, vus):
    avis = y >= 0
    r = bc.scores(y[avis], np.unique(z[avis], return_inverse=True)[1].ravel(), vus[avis], np.zeros(int(avis.sum()), int))
    r["points_notes"] = int(avis.sum())
    return r


def accord(a, b):
    commun = (a >= 0) & (b >= 0)
    return {"points_communs": int(commun.sum()), "accord": round(float((a[commun] == b[commun]).mean()), 4)}


def lancer():
    dossier = SORTIE / CAS
    resultats, accords = {}, {}
    for chemin in sorted(dossier.glob("verite_*.npz")):
        n = chemin.stem.split("_")[1]
        with np.load(chemin) as f:
            tous, vus = f["tous"], f["vus"]
        v = verites(tous)
        accords[n] = {"geometrique_contre_labels_2": accord(v["geometrique"], v["labels_2"]),
                      "laiton": int((v["labels_3"] == 2).sum())}
        for prediction in sorted(dossier.glob(f"*_{n}.npy")):
            z = np.load(prediction)
            resultats[prediction.stem] = {nom: noter(y, z, vus) for nom, y in v.items()}
            ligne = {nom: (r["miou"], r["ari"]) for nom, r in resultats[prediction.stem].items()}
            print(prediction.stem, ligne, flush=True)
    (dossier / "verites.json").write_text(json.dumps({"cas": CAS, "accords": accords, "resultats": resultats},
                                                     indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    lancer()
