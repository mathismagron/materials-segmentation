"""E012 : séparer des métaux de couleurs différentes (Q14, S16) sans laisser la couleur diffuse peser.

Scènes simulées aux angles réels d'une table de mesures, en réflectance absolue. Les diélectriques ont un diffus
coloré (3 bandes de couleur croisées avec les matériaux) et un reflet gris de F0 0,04. Les métaux n'ont pas de diffus
et un reflet coloré. Chaque scène est segmentée avec et sans les candidats métal, puis régularisée (E011).
"""

import argparse
import json
from pathlib import Path

import numpy as np

from matseg import ajustement as aj
from matseg import chaine
from matseg.diffus import charger
from matseg.etape_b import BRUIT_NOIR, COULEURS, DEFAUTS, MESURES_MINI, identifiables, planter
from matseg.mesures import N_LED, charger_table, dossier_table, normer
from matseg.tous_les_points import tirage

OR, CUIVRE, ACIER, ALU = (1.0, 0.78, 0.34), (0.95, 0.64, 0.54), (0.56, 0.57, 0.58), (0.91, 0.92, 0.92)
PLASTIQUE = (0.04, 0.04, 0.04)
# matériau : (rugosité, F0 par canal, métal)
SCENES = {
    "piege_dielectrique": [(0.1, PLASTIQUE, False), (0.3, PLASTIQUE, False), (0.6, PLASTIQUE, False)],
    "or_contre_acier": [(0.2, OR, True), (0.2, ACIER, True)],
    "cuivre_contre_or": [(0.2, CUIVRE, True), (0.2, OR, True)],
    "noir_brillant_contre_acier": [(0.2, PLASTIQUE, False), (0.2, ACIER, True)],
    "quatre": [(0.2, OR, True), (0.2, ACIER, True), (0.2, PLASTIQUE, False), (0.5, PLASTIQUE, False)],
    "un_seul_alu": [(0.15, ALU, True)],
}


def simuler_mixte(d, mats, materiau, couleur, defauts, rng, queue=0.0):
    """Valeurs en réflectance absolue. `queue` mélange au lobe une part de lobe deux fois plus large (hors modèle)."""
    n = d["n0"]
    if defauts["normale_deg"]:
        n = normer(n + np.tan(np.radians(defauts["normale_deg"])) / 1.177 * rng.standard_normal(n.shape))
    nl, nv, nh = aj.angles(d, n)
    diff = aj.diffus(nl, nv, d["lv"], defauts["sigma"])
    m = np.zeros((*nl.shape, 3), np.float32)
    par_obs = materiau[d["i"]]
    for j, (alpha, f0, metal) in enumerate(mats):
        lignes = par_obs == j
        lobe = (1 - queue) * aj.ggx(nl[lignes], nv[lignes], nh[lignes], alpha)
        if queue:
            lobe = lobe + queue * aj.ggx(nl[lignes], nv[lignes], nh[lignes], min(2 * alpha, 0.9))
        valeur = np.asarray(f0)[None, None] * lobe[..., None]
        if not metal:
            valeur = valeur + COULEURS[couleur[d["i"][lignes]]][:, None, :] * diff[lignes][..., None]
        m[lignes] = valeur
    m = m * (1 + defauts["gain"] * rng.standard_normal(N_LED))[None, :, None]
    if defauts["bruit"]:
        m = m * (1 + defauts["bruit"] * rng.standard_normal(m.shape, dtype=np.float32))
        m = m + BRUIT_NOIR * rng.standard_normal(m.shape, dtype=np.float32)
    return m.astype(np.float32)


def scene(objet, tier, nom, defauts, graine, queue=0.0, n_points=5000):
    t = charger_table(dossier_table(objet, tier, 50000))
    d = charger(t, n_points)
    tires = tirage(t, n_points)
    tous = np.asarray(t["points"])[tires].astype(float)
    vus = np.isin(tires, np.unique(d["obs_point"]))
    mats = SCENES[nom]
    materiau, couleur = planter(tous, len(mats))
    ok = d["drapeaux"] == 0
    rng = np.random.default_rng(graine)
    m = simuler_mixte(d, mats, materiau[vus], couleur[vus], DEFAUTS[defauts], rng, queue)
    ident = np.zeros(len(tous), bool)
    ident[vus] = identifiables(d, ok, MESURES_MINI)
    sortie = {"vrais": [(a, *f, int(me)) for a, f, me in mats]}
    for metaux in (False, True):
        r = chaine.segmenter(d, m, tous, vus, metaux)
        etiquettes, brut = r["par_lam"][chaine.LAM], r["brut"]
        sortie["avec_metaux" if metaux else "sans_metaux"] = {
            "k_estime": r["k_avant_elagage"],
            "k_apres_elagage": r["k"],
            "materiaux_trouves": r["materiaux"],
            "gains": r["gains"],
            "normales": r["normales"],
            "ari_tous": round(aj.ari(etiquettes, materiau), 4),
            "ari_identifiables": round(aj.ari(etiquettes[ident], materiau[ident]), 4) if len(mats) > 1 else None,
            "ari_sans_coupe": round(aj.ari(brut, materiau), 4),
        }
    return sortie


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sortie", type=Path, default=Path("runs/E012_metaux"))
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    plan = [("rock", "d8", nom, "realiste", 0, 0.0) for nom in SCENES]
    plan += [("rock", "d8", nom, "realiste", 1, 0.3) for nom in ("or_contre_acier", "quatre", "un_seul_alu")]
    plan += [("sneakers", "d4", nom, "realiste", 2, 0.0) for nom in ("quatre", "piege_dielectrique")]
    resultats = {}
    for objet, tier, nom, defauts, graine, queue in plan:
        cle = f"{objet} {tier} | {nom} | {defauts} | queue {queue} | graine {graine}"
        resultats[cle] = scene(objet, tier, nom, defauts, graine, queue)
        print(cle, json.dumps(resultats[cle], ensure_ascii=False), flush=True)
        (a.sortie / "metaux.json").write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")
