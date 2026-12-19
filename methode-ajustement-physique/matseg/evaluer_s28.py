"""E065. Calcul figé des partitions, suivi d'une commande de notation distincte."""
import argparse
import json
from pathlib import Path

import numpy as np

from matseg.cohesion import noms
from matseg.partition_ouverte import partition
from matseg.selection_s28 import alternatives
from matseg.vues_s28 import SORTIE as ENTREES, SERIES

SORTIE = Path("runs/E065")
METHODES = ("e056", "e061", "large", "local", "e065")


def produire(serie):
    fichiers = {nom: ENTREES/serie/f"{nom}.npz" for nom in noms(serie)}
    for f in fichiers.values():
        if not f.is_file():
            raise FileNotFoundError(f)
    dossier = SORTIE/serie
    dossier.mkdir(parents=True, exist_ok=False)
    for nom, f in fichiers.items():
        with np.load(f) as archive:
            r = dict(archive)
        p, n = r["points"], r["normales"]
        z = partition(p, n, r["signatures"][0], r["comptes"][0])[0]
        sorties, info = alternatives(r, toutes=True)
        sorties["e056"] = z
        if "pics" in r:
            sorties["pics"] = r["pics"]
        for cle, labels in sorties.items():
            if labels.shape != (len(p),) or not np.array_equal(np.unique(labels), np.arange(labels.max()+1)):
                raise ValueError(f"{nom} : partition invalide pour {cle}")
        np.savez_compressed(dossier/f"{nom}.npz", points=p, ids=r["ids"], **sorties)
        (dossier/f"{nom}.json").write_text(json.dumps(info, indent=2, allow_nan=False))
        print(nom, flush=True)


def score(y, z):
    from matseg.noter_ouverte import mesurer
    b = mesurer(y, z)
    b["k_notes"] = len(np.unique(z[y >= 0]))
    b["miou_sym"] = sum(b["iou"])/max(b["cible"], b["k_notes"])
    b["effectifs"] = np.bincount(z).tolist()
    return b


def accord(nom, r, methodes):
    from matseg.ajustement import ari
    with np.load(SORTIE/"developpement"/f"{nom}.npz") as ancien:
        ids, i, j = np.intersect1d(ancien["ids"], r["ids"], return_indices=True)
        np.testing.assert_array_equal(ancien["points"][i], r["points"][j])
        return {"points": len(ids), **{m: ari(ancien[m][i], r[m][j]) for m in methodes}}


def noter(serie):
    from matseg.explorer_s28 import references
    from matseg.noter_ouverte import reference_banc
    from matseg import controle_couleur as cc
    dossier = SORTIE/serie
    bilan, peintures, stabilite = {}, {}, {}
    for nom in noms(serie):
        with np.load(dossier/f"{nom}.npz") as r, np.load(ENTREES/serie/f"{nom}.npz") as x:
            p, ids = r["points"], r["ids"]
            np.testing.assert_array_equal(p, x["points"])
            np.testing.assert_array_equal(ids, x["ids"])
            methodes = list(METHODES)
            if serie == "couleur":
                objet, scene, couleur = nom.split("-")
                cle = f"{objet}/{scene}"
                if cle not in peintures:
                    peintures[cle] = (p, {m: {} for m in methodes})
                points, resultats = peintures[cle]
                np.testing.assert_array_equal(points, p)
                for m in methodes:
                    resultats[m][couleur] = r[m]
                continue
            if serie == "banc":
                refs = {nom: reference_banc(nom, ids, p)}
            else:
                methodes.append("pics")
                refs = references(nom, p, ids)
            if serie == "densite":
                stabilite[nom] = accord(nom, r, methodes)
            for cle, y in refs.items():
                bilan[cle] = {m: score(y, r[m]) for m in methodes}
                print(cle, *(f"{m} {v['k']} {v['miou']:.4f} {v['ari']:.4f}" for m, v in bilan[cle].items()))
    for cle, (p, resultats) in peintures.items():
        bilan[cle] = {m: cc.noter(p, cle.split("/")[1], a, etendu=True) for m, a in resultats.items()}
        print(cle, *(f"{m} {v['reussi']} {v['ari_A_B']}" for m, v in bilan[cle].items()))
    for fichier, contenu in (("bilan", bilan), ("accord", stabilite)):
        if contenu:
            (dossier/f"{fichier}.json").write_text(json.dumps(contenu, indent=2, allow_nan=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["predire", "noter"])
    ap.add_argument("serie", choices=SERIES)
    a = ap.parse_args()
    (produire if a.action == "predire" else noter)(a.serie)
