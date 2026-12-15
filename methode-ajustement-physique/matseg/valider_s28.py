"""E066. Validation séparée sur les trois nouveaux tirages et les témoins d'E065."""
import argparse
import json

import numpy as np

from matseg.cohesion import noms
from matseg.confirmation import SORTIE, TIRAGES, confirmer, demander_pics, tirages
from matseg.contrastes import champs, diffuser, transition
from matseg.evaluer_s28 import SORTIE as ANCIEN, score
from matseg.groupes_stables import diviser
from matseg.selection_s28 import alternatives
from matseg.vues_s28 import OBJETS, SERIES, SORTIE as ENTREES, pics, tables


def archives(serie):
    for nom in noms(serie):
        dossier = ANCIEN/serie
        with np.load(dossier/f"{nom}.npz") as r:
            info = json.loads((dossier/f"{nom}.json").read_text())
            valeurs = {k: r[k] for k in ("points", "ids", "e061", "e065")}
            if "pics" in r:
                valeurs["pics"] = r["pics"]
        if "pics" not in valeurs and demander_pics(valeurs["e065"], info["choix"]):
            t = next(t for cle, t in tables(serie) if cle == nom)
            np.testing.assert_array_equal(t["points"][valeurs["ids"]], valeurs["points"])
            valeurs["pics"] = pics(t, valeurs["ids"])
        yield nom, valeurs, info


def inedits(serie):
    for nom in OBJETS:
        with np.load(SORTIE/"entrees"/serie/f"{nom}.npz") as f:
            r = dict(f)
        np.testing.assert_array_equal(r["ids"], tirages(50000)[TIRAGES.index(serie)])
        p, n = r["points"], r["normales"]
        sorties, info = alternatives(r)
        g = transition(p, n)
        d = champs(r, "normales")
        normales = diviser(*diffuser(g, d, 12), d)[0]
        yield nom, dict(points=p, ids=r["ids"], normales=normales, pics=r["pics"],
                        e061=sorties["e061"], e065=sorties["e065"]), info


def produire(serie):
    dossier = SORTIE/serie
    dossier.mkdir(parents=True, exist_ok=False)
    for nom, valeurs, info in (inedits(serie) if serie in TIRAGES else archives(serie)):
        z = confirmer(valeurs["e065"], info["choix"], valeurs.get("pics"))
        np.savez_compressed(dossier/f"{nom}.npz", **valeurs, e066=z)
        (dossier/f"{nom}.json").write_text(json.dumps(info, indent=2, allow_nan=False))
        print(serie, nom, flush=True)


def noter(serie):
    from matseg.explorer_s28 import references
    from matseg.ajustement import ari

    dossier = SORTIE/serie
    bilan = {}
    if serie in ("banc", "couleur"):
        from matseg import controle_couleur as cc
        from matseg.noter_ouverte import reference_banc
        peintures = {}
        identiques = 0
        for nom in noms(serie):
            with np.load(dossier/f"{nom}.npz") as r, np.load(ENTREES/serie/f"{nom}.npz") as x:
                np.testing.assert_array_equal(r["points"], x["points"])
                np.testing.assert_array_equal(r["ids"], x["ids"])
                identiques += int(np.array_equal(r["e065"], r["e066"]))
                if serie == "banc":
                    y = reference_banc(nom, r["ids"], r["points"])
                    bilan[nom] = score(y, r["e066"])
                else:
                    objet, scene, couleur = nom.split("-")
                    cle = f"{objet}/{scene}"
                    p, z = peintures.setdefault(cle, (r["points"], {}))
                    np.testing.assert_array_equal(p, r["points"])
                    z[couleur] = r["e066"]
        for cle, (p, z) in peintures.items():
            bilan[cle] = cc.noter(p, cle.split("/")[1], z, etendu=True)
        bilan["identiques"] = identiques
        print(serie, identiques, "identiques sur", len(noms(serie)))
    else:
        for nom in (OBJETS if serie in TIRAGES else noms(serie)):
            fichier = (SORTIE/"entrees" if serie in TIRAGES else ENTREES)/serie/f"{nom}.npz"
            with np.load(dossier/f"{nom}.npz") as r, np.load(fichier) as x:
                np.testing.assert_array_equal(r["points"], x["points"])
                np.testing.assert_array_equal(r["ids"], x["ids"])
                for cle, y in references(nom, r["points"], r["ids"]).items():
                    bilan[cle] = {m: score(y, r[m]) for m in r.files if m not in ("points", "ids")}
                    print(serie, cle, *(f"{m} {v['k']} {v['miou']:.4f} {v['ari']:.4f}"
                                       for m, v in bilan[cle].items()), flush=True)
                if serie == "densite":
                    with np.load(SORTIE/"developpement"/f"{nom}.npz") as a:
                        _, i, j = np.intersect1d(a["ids"], r["ids"], return_indices=True)
                        np.testing.assert_array_equal(a["points"][i], r["points"][j])
                        print(nom, "accord", len(i), ari(a["e066"][i], r["e066"][j]))
    (dossier/"bilan.json").write_text(json.dumps(bilan, indent=2, allow_nan=False))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["predire", "noter"])
    ap.add_argument("series", nargs="+", choices=(*SERIES, *TIRAGES))
    args = ap.parse_args()
    for serie in args.series:
        (produire if args.action == "predire" else noter)(serie)
