"""E029 : toutes les méthodes de la branche sur les objets réels de MARTINE, avec le lanceur et la notation d'E026.

Même prédiction que sur le banc (`banc_cluster.predire`), mêmes densités, mêmes scores. Vérité disponible :
- plusieurs objets traités ensemble : l'objet d'origine de chaque point (les deux sphères de calibration)
- un objet dont les labels sont publiés en version 1 au moins sur le dépôt du projet (`moka_pot` en 3 matières,
  `sneakers` en 16, relus) : la matière du point de vérité le plus proche (`matseg.sources.labels_martine`).
  Remplace l'annotation approximative d'`etape_c.annoter_moka` depuis le 2026-12-14. Pour `moka_pot`, la clé
  `labels_2` donne aussi les scores sans le laiton, dans la convention binaire
  des fiches E029 à E047 (`etape_c.verite_moka`)
- sinon, un objet d'une seule matière : tout le point est dans le matériau 0 (`rock`, chaque sphère seule, `lego`
  hors briques transparentes). Les labels en version 0 de `rock` et `lego` sont des préannotations non relues, pas
  utilisées ici

    uv run python -m matseg.reel                    # les 7 cas, toutes les méthodes, sorties dans runs/E029_reel/
"""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from matseg import banc_cluster as bc
from matseg import etape_c
from matseg.sources import labels_martine, provenance

SORTIE = Path("runs/E029_reel")
CAS = {
    "spheres_ensemble": ("sphere_lambertian", "sphere_specular"),
    "sphere_lambertian": ("sphere_lambertian",),
    "sphere_specular": ("sphere_specular",),
    "rock_d8": ("rock_d8",),
    "moka_pot_d8": ("moka_pot_d8",),
    "lego_d8": ("lego_d8",),
    "sneakers_d4": ("sneakers_d4",),
}
METHODES = (("e016", 6000), ("e018", 20000), ("e020_modes", 20000), ("e020_melange", 20000),
            ("e023_pics_locaux", 6000), ("e024_pics_verifies", 6000), ("e027_lobes", 6000), ("e030_placebo", 6000), ("e031_regions", 6000), ("e033_lobes", 6000), ("e033_regions", 6000), ("e034_lobes", 6000), ("e034_regions", 6000), ("e035_lobes", 6000), ("e035_regions", 6000),
            ("e037_angles", 6000))


def donnees(noms, n_points):
    """Comme `banc_cluster.donnees`, à partir des tables de MARTINE : mesures, points, normales, points vus."""
    d, tous, vus, poses = etape_c.charger_noms(noms, n_points)
    d["local"] = np.flatnonzero(vus)[d["i"]]
    normales = np.concatenate([np.asarray(t["normales"])[tires] for t, tires in poses]).astype(np.float64)
    bornes = np.cumsum([0] + [len(p[1]) for p in poses])
    return d, tous, normales, vus, bornes


def verite(cas, tous, bornes, detail=False):
    """Matière de chaque point, -1 sans avis. Avec `detail`, aussi ce qui la fournit."""
    y, origine = _verite(cas, tous, bornes)
    return (y, origine) if detail else y


def _verite(cas, tous, bornes):
    if len(CAS[cas]) > 1:
        return np.repeat(np.arange(len(CAS[cas])), np.diff(bornes)), {"source": "objet d'origine de chaque point"}
    nom = CAS[cas][0]
    if not nom.startswith("sphere_"):
        objet, tier = nom.rsplit("_", 1)
        y, fiche = labels_martine(objet, tier, tous)
        if y is not None:
            avis = y >= 0
            y[avis] = np.unique(y[avis], return_inverse=True)[1].ravel()
            return y, {"source": f"labels publiés de {objet}", "version": fiche["version"],
                       "statut": fiche.get("statut", ""), "materiaux": [m["nom"] for m in fiche["materiaux"]]}
    return np.zeros(len(tous), int), {"source": "une seule matière"}


def lancer(cas, methodes=METHODES):
    dossier = SORTIE / cas
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / "scores.json"
    resultats = json.loads(chemin.read_text(encoding="utf-8"))["resultats"] if chemin.exists() else {}
    for n_points in sorted({n for _, n in methodes}):
        d, tous, normales, vus, bornes = donnees(CAS[cas], n_points)
        y, origine = verite(cas, tous, bornes, detail=True)
        avis = y >= 0
        np.savez(dossier / f"verite_{n_points}.npz", y=y, vus=vus, tous=tous)
        y2 = etape_c.verite_moka(tous, "labels_2") if cas == "moka_pot_d8" else None
        for methode, n in methodes:
            if n != n_points:
                continue
            debut = perf_counter()
            z, info = bc.predire(methode, d, tous, normales, vus, int(y.max()) + 1)
            secondes = round(perf_counter() - debut, 1)
            z = np.unique(z, return_inverse=True)[1].ravel()
            cle = f"{methode}_{n_points}"
            np.save(dossier / f"{cle}.npy", z)
            r = bc.scores(y[avis], np.unique(z[avis], return_inverse=True)[1].ravel(), vus[avis], np.zeros(int(avis.sum()), int))
            r.update(k=int(len(np.unique(z))), secondes=secondes, points=int(len(tous)), points_notes=int(avis.sum()),
                     part_vus=round(float(vus.mean()), 4), info=info)
            if y2 is not None:
                a2 = y2 >= 0
                r["labels_2"] = bc.scores(y2[a2], np.unique(z[a2], return_inverse=True)[1].ravel(), vus[a2],
                                          np.zeros(int(a2.sum()), int))
            resultats[cle] = r
            print(cas, cle, {c: v for c, v in r.items() if c != "info"}, flush=True)
            objets = [o if o.startswith("sphere_") else o.rsplit("_", 1)[0] for o in CAS[cas]]
            chemin.write_text(json.dumps({"cas": cas, "objets": list(CAS[cas]), "verite": origine,
                                          "donnees": provenance("martine", objets), "resultats": resultats}, indent=1,
                                         ensure_ascii=False, default=float), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cas", nargs="*", choices=list(CAS), help="les 7 cas par défaut")
    ap.add_argument("--methodes", nargs="+", help="noms_densité, par exemple e027_lobes_6000 ; toutes par défaut")
    a = ap.parse_args()
    choix = METHODES if not a.methodes else tuple(m for m in METHODES if f"{m[0]}_{m[1]}" in a.methodes)
    for cas in a.cas or list(CAS):
        lancer(cas, choix)
