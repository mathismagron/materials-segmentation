"""E011 : donner un matériau à tous les points (Q16), y compris ceux qui ne voient aucun reflet ou aucune caméra.

Scènes simulées comme à l'étape B (E010), sur les vrais angles d'une table de mesures. Le réglage `lam` se choisit
sur une seule scène (`rock`, bandes, défauts réalistes, graine 0), puis se vérifie sans retouche sur d'autres
tirages, d'autres découpages (taches) et d'autres objets.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from matseg import ajustement as aj
from matseg import chaine
from matseg.diffus import charger
from matseg.etape_b import DEFAUTS, MESURES_MINI, identifiables, planter, simuler
from matseg.mesures import charger_table, dossier_table

LAMS = [1.0, 3.0, 10.0, 30.0]
ALPHAS = [0.1, 0.3, 0.6]


def tirage(t, n_points, graine=0):
    """Les points tirés par `charger`, vus ou non, dans le même ordre que ses indices."""
    debut = np.asarray(t["debut"])
    return np.sort(np.random.default_rng(graine).choice(len(debut) - 1, min(n_points, len(debut) - 1), replace=False))


def taches(points, n_materiaux, n_taches, rng):
    """Cellules de Voronoï de tailles variées, chacune d'un matériau tiré au hasard, au moins une par matériau."""
    centres = points[rng.choice(len(points), n_taches, replace=False)]
    cellule = aj.cKDTree(centres).query(points)[1]
    materiau_cellule = np.concatenate([np.arange(n_materiaux), rng.integers(0, n_materiaux, n_taches - n_materiaux)])
    return materiau_cellule[cellule]


def minorite(points, part, rng):
    """Une tache d'un second matériau sur `part` de la surface, autour d'un point tiré au hasard."""
    centre = points[rng.integers(len(points))]
    distance = np.linalg.norm(points - centre, axis=1)
    return (distance <= np.quantile(distance, part)).astype(int)


def mesurer(sorties, vrai, ident, vus, couleur):
    groupes = {"tous": np.ones(len(vrai), bool), "vus": vus, "identifiables": ident, "non_identifiables": vus & ~ident, "jamais_vus": ~vus}
    groupes.update({f"couleur_{c}": couleur == c for c in range(3)})
    return {
        nom: {g: (round(aj.ari(e[sel], vrai[sel]), 4) if sel.sum() > 1 else None) for g, sel in groupes.items()}
        for nom, e in sorties.items()
    }


def scene(objet, tier, table, n_points, decoupage, defauts, graine, lams):
    t = charger_table(dossier_table(objet, tier, table))
    d = charger(t, n_points)
    tires = tirage(t, n_points)
    tous = np.asarray(t["points"])[tires].astype(float)
    vus = np.isin(tires, np.unique(d["obs_point"]))
    rng = np.random.default_rng(graine)
    alphas = ALPHAS
    if decoupage == "bandes":
        materiau, couleur = planter(tous, len(ALPHAS))
    elif decoupage == "taches":
        materiau, couleur = taches(tous, len(ALPHAS), 24, rng), planter(tous, len(ALPHAS))[1]
    else:
        materiau, couleur, alphas = minorite(tous, 0.03, rng), planter(tous, len(ALPHAS))[1], [0.15, 0.45]
    ok = d["drapeaux"] == 0
    m = simuler(d, alphas, materiau[vus], couleur[vus], DEFAUTS[defauts], rng)
    r = chaine.segmenter(d, m, tous, vus, metaux=False, lams=lams)
    sorties = {"brut": r["brut"], **{f"coupe_lam_{lam}": e for lam, e in r["par_lam"].items()}}
    ident = np.zeros(len(tous), bool)
    ident[vus] = identifiables(d, ok, MESURES_MINI)
    return {
        "points": int(len(tous)),
        "part_vus": round(float(vus.mean()), 4),
        "part_identifiables": round(float(ident.mean()), 4),
        "k_estime": r["k_avant_elagage"],
        "k_apres_elagage": r["k"],
        "materiaux_trouves": r["materiaux"],
        "normales": r["normales"],
        "part_du_plus_petit_materiau": round(float(np.bincount(materiau).min() / len(materiau)), 4),
        "ari": mesurer(sorties, materiau, ident, vus, couleur),
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sortie", type=Path, default=Path("runs/E011_tous_les_points"))
    ap.add_argument("--points", type=int, default=5000)
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    plan = [("reglage", "rock", "d8", "bandes", "realiste", 0)]
    plan += [("controle", "rock", "d8", "bandes", "realiste", g) for g in (1, 2, 3)]
    plan += [("controle", "rock", "d8", "bandes", "hors_famille", 4)]
    plan += [("controle", "rock", "d8", "taches", "realiste", g) for g in (5, 6)]
    plan += [("controle", o, ti, dec, "realiste", 7) for o, ti in (("sneakers", "d4"), ("lego", "d8")) for dec in ("bandes", "taches")]
    plan += [("controle", "rock", "d8", "minorite", "realiste", g) for g in (8, 9)]
    resultats = {}
    for role, objet, tier, decoupage, defauts, graine in plan:
        cle = f"{role} | {objet} {tier} | {decoupage} | {defauts} | graine {graine}"
        resultats[cle] = scene(objet, tier, 50000, a.points, decoupage, defauts, graine, LAMS)
        print(cle, json.dumps(resultats[cle], ensure_ascii=False), flush=True)
        (a.sortie / "tous_les_points.json").write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")
