"""E040. Seuil des pics, couverture angulaire et sensibilité à l'échelle sur les photos de MARTINE.

    python -m matseg.transfert_pics rock_d8 lego_d8 moka_pot_d8
"""

import argparse
import json
from pathlib import Path

import numpy as np

from matseg import banc_cluster as bc
from matseg import etape_c, pics_angles, reel
from matseg.mesures import charger_table
from matseg.tous_les_points import tirage

SORTIE = Path("runs/E040")
OBJETS = ("rock_d8", "lego_d8", "moka_pot_d8")
ABSOLU = "e039_absolu_brut"
ESSAIS = [(m, 1.) for m in ("e018", "e020_modes", "e037_angles", *pics_angles.ABLATIONS)]
ESSAIS += [(ABSOLU, 0.5), (ABSOLU, 1.5)]


def noter(y, z, vus):
    """Les points sans annotation restent prédits. Seule la notation les écarte."""
    avis = y >= 0
    if not avis.any() or not np.isfinite(z).all() or (z < 0).any() or z.shape != y.shape:
        raise ValueError("Annotation vide ou prédiction incomplète")
    notes = np.unique(z[avis], return_inverse=True)[1].ravel()
    b = bc.scores(y[avis], notes, vus[avis], np.zeros(avis.sum(), int))
    b["k_tous"] = len(np.unique(z))
    b["effectifs"] = np.bincount(z).tolist()
    b["effectifs_notes"] = np.bincount(z[avis], minlength=len(b["effectifs"])).tolist()
    return b


def reference(objet, points, bornes):
    y = etape_c.verite_moka(points) if objet == "moka_pot_d8" else reel.verite(objet, points, bornes)
    if objet == "lego_d8":
        t = charger_table(etape_c.table(objet))
        idx = tirage(t, len(points))
        if not np.array_equal(points, t["points"][idx]):
            raise ValueError("Le masque transparent et les points ne sont pas alignés")
        y[t["masque_transparent"][idx].astype(bool).ravel()] = -1
    return y


def lancer(objet, n, essais=None, sortie=None):
    essais = essais or ESSAIS
    d, points, normales, vus, bornes = reel.donnees((objet,), n)
    dossier = (sortie or SORTIE) / objet / str(n)
    dossier.mkdir(parents=True, exist_ok=True)
    y = reference(objet, points, bornes)
    np.savez(dossier / "reference.npz", y=y, vus=vus, points=points)
    chemin = dossier / "scores.json"
    resultats = json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}
    for methode, facteur in essais:
        cle = methode if facteur == 1 else f"{methode}_x{facteur}"
        # Le facteur modélise une erreur d'échelle après acquisition, les saturations restent celles des images.
        donnees = d if facteur == 1 else dict(d, m=d["m"] * facteur)
        z, _ = bc.predire(methode, donnees, points, normales, vus, k_vrai=None)
        r = noter(y, z, vus)
        np.save(dossier / f"{cle}.npy", z)
        resultats[cle] = r
        print(objet, n, cle, "K tous/notés", r["k_tous"], r["k"], "mIoU", r["miou"], flush=True)
        chemin.write_text(json.dumps(resultats, indent=1, default=float), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objets", nargs="+", choices=OBJETS)
    ap.add_argument("--points", type=int, nargs="+", default=[6000, 20000])
    ap.add_argument("--methodes", nargs="+", help="E042 : méthodes à l'échelle 1, à la place des essais d'E040")
    ap.add_argument("--sortie", type=Path, help="E042 : dossier d'un nouvel essai, à la place de runs/E040")
    etape_c.option_verite(ap)
    a = ap.parse_args()
    etape_c.choisir_verite(a)
    for objet in a.objets:
        for n in a.points:
            lancer(objet, n, [(m, 1.) for m in a.methodes] if a.methodes else None, a.sortie)
