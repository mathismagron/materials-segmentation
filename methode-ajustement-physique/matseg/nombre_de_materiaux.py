"""E014 : quel critère donne le bon nombre de matériaux, en simulation et sur des objets réels de réponse connue ?

Réponses connues : `rock` (1 matière), sphère mate et boule vernie (1 chacune, 2 ensemble), et les scènes simulées.
Pour chaque scène, à chaque ajout d'un matériau : gain relatif du coût total (brut ou en log par point) et support
(nombre de points dont le résidu baisse d'au moins 1,5 fois). Aucun seuil n'est choisi ici, on regarde d'abord.
"""

import json
from pathlib import Path

import numpy as np

from matseg import ajustement as aj
from matseg import chaine
from matseg.diffus import charger, normales
from matseg.echelle import ECHELLE_RVB
from matseg.etape_b import DEFAUTS, planter, simuler
from matseg.etape_c import charger_noms
from matseg.mesures import charger_table, dossier_table
from matseg.metaux import SCENES, simuler_mixte
from matseg.tous_les_points import tirage


def profil(d, m, k_max=5):
    ok = d["drapeaux"] == 0
    sigma = chaine.choisir_sigma(d, m)
    n, info = normales(d, m, sigma)
    cout, candidats, _ = aj.couts(d, m, n, ok, sigma, True, chaine.PLANCHER, chaine.RASANT, metaux=True)
    assez = aj.nombre_de_mesures(d, n, ok, chaine.RASANT) >= chaine.MESURES_MINI
    cout = cout[assez]
    sortie = {"points": int(assez.sum()), "normales": info}
    for log in (False, True):
        etapes = aj.regrouper(cout, k_max, log=log)
        totaux = np.array([e[2] for e in etapes])
        cle = "log" if log else "brut"
        sortie[cle] = {
            "gains_relatifs": np.round((totaux[:-1] - totaux[1:]) / abs(totaux[-1] if not log else len(cout)), 4).tolist(),
            "supports": aj.supports(cout, etapes),
            "materiaux": [[np.round(aj.decrire(c, candidats), 3).tolist() for c in e[1]] for e in etapes[:4]],
        }
    return sortie


def simulee(nom, objet="rock", tier="d8", graine=0):
    t = charger_table(dossier_table(objet, tier, 50000))
    d = charger(t, 5000)
    tous = np.asarray(t["points"])[tirage(t, 5000)].astype(float)
    vus = np.isin(tirage(t, 5000), np.unique(d["obs_point"]))
    rng = np.random.default_rng(graine)
    if nom in SCENES:
        mats = SCENES[nom]
        materiau, couleur = planter(tous, len(mats))
        return d, simuler_mixte(d, mats, materiau[vus], couleur[vus], DEFAUTS["realiste"], rng), len(mats)
    alphas = {"piege": [0.1, 0.3, 0.6], "un_seul": [0.2]}[nom]
    materiau, couleur = planter(tous, len(alphas))
    return d, simuler(d, alphas, materiau[vus], couleur[vus], DEFAUTS["realiste"], rng), len(alphas)


if __name__ == "__main__":
    sortie = Path("runs/E014_nombre")
    sortie.mkdir(parents=True, exist_ok=True)
    resultats = {}
    plan = [("sim", n) for n in ("piege", "un_seul", "quatre", "un_seul_alu", "or_contre_acier", "noir_brillant_contre_acier")]
    plan += [("reel", ["rock_d8"]), ("reel", ["sphere_lambertian"]), ("reel", ["sphere_specular"]), ("reel", ["sphere_lambertian", "sphere_specular"])]
    for genre, nom in plan:
        if genre == "sim":
            d, m, k_vrai = simulee(nom)
            cle = f"simulation | {nom}"
        else:
            d = charger_noms(nom, 10000)[0]
            m, k_vrai = d["m"] * ECHELLE_RVB, len(nom) if "sphere_lambertian" in nom and len(nom) == 2 else 1
            cle = "reel | " + "+".join(nom)
        resultats[cle] = {"k_vrai": k_vrai, **profil(d, m)}
        print(cle, json.dumps(resultats[cle], ensure_ascii=False), flush=True)
        (sortie / "nombre.json").write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")
