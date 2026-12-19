"""Notation séparée E068 et E069. Les prédictions sont en lecture seule."""
import argparse
from itertools import combinations, product
import json

import numpy as np

from matseg.ajustement import ari
from matseg.courbes_s29 import SORTIE as SYNTH, FORMES, CAS, PEINTURES, forme, references
from matseg.evaluer_s28 import score
from matseg.explorer_s28 import references as etiquettes
from matseg.mesures import racine
from matseg.stabilite_s29 import OBJETS, PARTAGES, SORTIE, TAILLES, tirages

METHODES = ("pics", "e061", "e065", "e066")


def ecrire(f, bilan):
    f.write_text(json.dumps(bilan, indent=2, allow_nan=False), encoding="utf-8")


def condition(y, pred):
    notes = {nom: score(y, pred[nom]) for nom in PEINTURES}
    accords = {nom: ari(pred["A"], pred[nom]) for nom in PEINTURES[1:]}
    juste = all(n["k"] == n["cible"] and n["ari"] >= .9 for n in notes.values())
    return dict(notes=notes, accords=accords, reussi=juste and min(accords.values()) >= .9)


def synthese(cas):
    resultat = {}
    for nom, c in FORMES.items():
        p = forme(c)[0]
        for k in (1, 2):
            d = SYNTH/nom/cas/str(k)
            y = references(p, k)
            vues, info, sat = {}, {}, {}
            for v in PEINTURES:
                with np.load(d/f"{v}.npz") as r:
                    np.testing.assert_array_equal(r["points"], p)
                    vues[v] = {m: r[m] for m in (*METHODES, "local", "large")}
                    info[v] = json.loads(str(r["info"]))
                    sat[v] = r["saturation"]
            notes = {m: condition(y, {v: z[m] for v, z in vues.items()}) for m in vues["A"]}
            changements = {v: int(np.unpackbits(sat[v] ^ sat["A"]).sum()) for v in PEINTURES}
            resultat[f"{nom}/{k}"] = dict(methodes=notes, info=info, changements_sat=changements)
    ecrire(SYNTH/f"{cas}.json", resultat)
    return resultat


def accord(a, b, noyau):
    ids, i, j = np.intersect1d(a["ids"], b["ids"], return_indices=True)
    mask = np.isin(ids, noyau)
    np.testing.assert_array_equal(ids[mask], noyau)
    mesures = {}
    for m in METHODES:
        u, v = a[m][i], b[m][j]
        mesures[m] = dict(commun=ari(u, v), noyau=ari(u[mask], v[mask]))
    return dict(n=len(ids), mesures=mesures)


def stabilite(nom):
    noyau, lots = tirages()
    d = SORTIE/nom
    t = racine()/"derived/mesures"/(nom+"_50000")
    points = np.load(t/"points.npy")
    np.testing.assert_equal(len(points), 50000)
    # Vérifier le lien entre prédictions et table avant de consulter les références.
    for seed in PARTAGES:
        with np.load(d/f"entrees_{seed}.npz") as r:
            np.testing.assert_array_equal(points[r["ids"]], r["points"])
    y = etiquettes(nom, points, np.arange(len(points)))
    sorties, notes, comparaison = {}, {}, {}
    noms = [f"{n}_{i}_{s}" for n, i in lots for s in PARTAGES] + ["demi_0", "demi_1"]
    for cle in noms:
        with np.load(d/f"{cle}.npz") as a:
            z = sorties[cle] = dict(a)
        ids = z["ids"]
        if cle.startswith("demi"):
            attendu = lots[6000, 0]
        else:
            n, i, seed = map(int, cle.split("_"))
            attendu = lots[n, i]
        np.testing.assert_array_equal(ids, attendu)
        assert not np.intersect1d(z["poses_a"], z["poses_b"]).size
        notes[cle] = {objet: {m: score(labels[ids], z[m]) for m in METHODES}
                      for objet, labels in y.items()}
    for n in TAILLES:
        for axe in ("poses", "points"):
            for g, (a, b) in product(range(3), combinations(range(3), 2)):
                def cle(j):
                    return f"{n}_{g}_{PARTAGES[j]}" if axe == "poses" else f"{n}_{j}_{PARTAGES[g]}"
                u, v = sorties[cle(a)], sorties[cle(b)]
                if axe == "poses":
                    for m in ("pics", "e061"):
                        np.testing.assert_array_equal(u[m], v[m])
                comparaison[f"{axe}_{n}_{g}_{a}_{b}"] = accord(u, v, noyau)
    for i, s in product(range(3), PARTAGES):
        a, b = [sorties[f"{n}_{i}_{s}"] for n in TAILLES]
        comparaison[f"densite_{i}_{s}"] = accord(a, b, noyau)
    for j in (0, 1):
        a = sorties[f"demi_{j}"]
        np.testing.assert_array_equal(np.union1d(a["poses_a"], a["poses_b"]),
                                      sorties["6000_0_6801"][("poses_a", "poses_b")[j]])
    comparaison["demis"] = accord(sorties["demi_0"], sorties["demi_1"], noyau)
    ecrire(d/"bilan.json", dict(notes=notes, comparaison=comparaison))
    for prefixe in ("poses_6000", "points_6000", "poses_20000", "points_20000", "densite", "demis"):
        valeurs = [v["mesures"]["e066"]["noyau"] for k, v in comparaison.items() if k.startswith(prefixe)]
        print(nom, prefixe, "moyenne, min", np.mean(valeurs), min(valeurs))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("series", nargs="+", choices=(*OBJETS, *CAS))
    for serie in ap.parse_args().series:
        if serie in OBJETS:
            stabilite(serie)
        else:
            mesures = synthese(serie)
            print(serie, {m: sum(r["methodes"][m]["reussi"] for r in mesures.values())
                          for m in mesures["selle/1"]["methodes"]})
