"""E015 : banc d'essai commun à toutes les scènes de contrôle.

Chaque scène est préparée une fois (normales et coûts des candidats, la partie lente), puis mise en cache dans
`runs/E015_cache/`. Les variantes de sélection et d'étiquetage se comparent ensuite en quelques secondes sur les mêmes
coûts. Les scènes d'E011 et d'E012 sont reconstruites à l'identique (mêmes graines, même ordre de tirage).

Familles de scènes :
- `e011` : diélectriques simulés d'E011 (13 scènes). La première est la scène de réglage.
- `e012` : métaux simulés d'E012 (11 scènes).
- `hf` : contrôle hors famille (`matseg.hors_famille`), jamais utilisé pour régler. `hfs` : sa variante sévère.
- `reel` : objets réels de réponse connue.
"""

import argparse
import json
import pickle
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from matseg import ajustement as aj
from matseg import chaine, hors_famille
from matseg.diffus import charger
from matseg.echelle import ECHELLE_RVB
from matseg.etape_b import DEFAUTS, MESURES_MINI, identifiables, planter, simuler
from matseg.mesures import charger_table, dossier_table
from matseg.metaux import ACIER, ALU, OR, SCENES, simuler_mixte
from matseg.tous_les_points import minorite, taches, tirage

CACHE = Path("runs/E015_cache")
PLASTIQUE_HF = (0.05, 0.05, 0.05)
SCENES_HF = {
    "bandes": [(0.08, PLASTIQUE_HF, False), (0.2, PLASTIQUE_HF, False), (0.45, PLASTIQUE_HF, False)],
    "taches": [(0.08, PLASTIQUE_HF, False), (0.2, PLASTIQUE_HF, False), (0.45, PLASTIQUE_HF, False)],
    "un_seul": [(0.2, PLASTIQUE_HF, False)],
    "or_contre_acier": [(0.15, OR, True), (0.15, ACIER, True)],
    "un_seul_alu": [(0.12, ALU, True)],
    "quatre": [(0.15, OR, True), (0.15, ACIER, True), (0.15, PLASTIQUE_HF, False), (0.45, PLASTIQUE_HF, False)],
    "minorite": [(0.35, PLASTIQUE_HF, False), (0.12, PLASTIQUE_HF, False)],
}


def plan():
    """Toutes les scènes : clé -> (famille, paramètres)."""
    p = {"e011 | rock d8 | bandes | realiste | graine 0": ("e011", ("rock", "d8", "bandes", "realiste", 0))}
    for g in (1, 2, 3):
        p[f"e011 | rock d8 | bandes | realiste | graine {g}"] = ("e011", ("rock", "d8", "bandes", "realiste", g))
    p["e011 | rock d8 | bandes | hors_famille | graine 4"] = ("e011", ("rock", "d8", "bandes", "hors_famille", 4))
    for g in (5, 6):
        p[f"e011 | rock d8 | taches | realiste | graine {g}"] = ("e011", ("rock", "d8", "taches", "realiste", g))
    for o, ti in (("sneakers", "d4"), ("lego", "d8")):
        for dec in ("bandes", "taches"):
            p[f"e011 | {o} {ti} | {dec} | realiste | graine 7"] = ("e011", (o, ti, dec, "realiste", 7))
    for g in (8, 9):
        p[f"e011 | rock d8 | minorite | realiste | graine {g}"] = ("e011", ("rock", "d8", "minorite", "realiste", g))
    for nom in SCENES:
        p[f"e012 | rock d8 | {nom} | queue 0.0 | graine 0"] = ("e012", ("rock", "d8", nom, 0, 0.0))
    for nom in ("or_contre_acier", "quatre", "un_seul_alu"):
        p[f"e012 | rock d8 | {nom} | queue 0.3 | graine 1"] = ("e012", ("rock", "d8", nom, 1, 0.3))
    for nom in ("quatre", "piege_dielectrique"):
        p[f"e012 | sneakers d4 | {nom} | queue 0.0 | graine 2"] = ("e012", ("sneakers", "d4", nom, 2, 0.0))
    for j, nom in enumerate(SCENES_HF):
        p[f"hf | rock d8 | {nom} | graine {20 + j}"] = ("hf", ("rock", "d8", nom, 20 + j))
    p["hf | lego d8 | bandes | graine 30"] = ("hf", ("lego", "d8", "bandes", 30))
    p["hf | sneakers d4 | quatre | graine 31"] = ("hf", ("sneakers", "d4", "quatre", 31))
    p["hfs | rock d8 | bandes | graine 40"] = ("hfs", ("rock", "d8", "bandes", 40))
    p["hfs | rock d8 | quatre | graine 41"] = ("hfs", ("rock", "d8", "quatre", 41))
    return p


def base(objet, tier, n_points):
    t = charger_table(dossier_table(objet, tier, 50000))
    d = charger(t, n_points)
    tires = tirage(t, n_points)
    tous = np.asarray(t["points"])[tires].astype(float)
    return d, tous, np.isin(tires, np.unique(d["obs_point"]))


def construire(famille, params, n_points=5000):
    """Entrées d'une scène simulée : mesures, points, vérité. Aucune vérité n'entre dans `d` ni dans `m`."""
    objet, tier = params[:2]
    d, tous, vus = base(objet, tier, n_points)
    couleur = planter(tous, 3)[1]
    detail = {}
    if famille == "e011":
        decoupage, defauts, graine = params[2:]
        rng, alphas = np.random.default_rng(graine), [0.1, 0.3, 0.6]
        if decoupage == "bandes":
            materiau = planter(tous, 3)[0]
        elif decoupage == "taches":
            materiau = taches(tous, 3, 24, rng)
        else:
            materiau, alphas = minorite(tous, 0.03, rng), [0.15, 0.45]
        m, metaux = simuler(d, alphas, materiau[vus], couleur[vus], DEFAUTS[defauts], rng), False
    elif famille == "e012":
        nom, graine, queue = params[2:]
        materiau = planter(tous, len(SCENES[nom]))[0]
        m = simuler_mixte(d, SCENES[nom], materiau[vus], couleur[vus], DEFAUTS["realiste"], np.random.default_rng(graine), queue)
        metaux = True
    else:
        nom, graine = params[2:]
        rng, mats = np.random.default_rng(graine), SCENES_HF[nom]
        if nom == "taches":
            materiau = taches(tous, 3, 24, rng)
        elif nom == "minorite":
            materiau = minorite(tous, 0.03, rng)
        else:
            materiau = planter(tous, len(mats))[0]
        defauts = hors_famille.SEVERE if famille == "hfs" else hors_famille.DEFAUTS
        m, metaux = hors_famille.simuler(d, tous[vus], mats, materiau[vus], couleur[vus], rng, defauts, detail), True
    ident = np.zeros(len(tous), bool)
    ident[vus] = identifiables(d, d["drapeaux"] == 0, MESURES_MINI)
    return d, m, {"tous": tous, "vus": vus, "vrai": materiau, "couleur": couleur, "ident": ident, "metaux": metaux, **detail}


def preparer(cle, n_points=5000, refaire=False, **options):
    """Prépare une scène du plan et la met en cache. Renvoie le chemin du cache."""
    suffixe = "".join(f"_{c}-{v}" for c, v in sorted(options.items()))
    chemin = CACHE / (cle.replace(" | ", "__").replace(" ", "_") + f"_{n_points}{suffixe}.pkl")
    if chemin.exists() and not refaire:
        return chemin
    famille, params = plan()[cle]
    d, m, scene = construire(famille, params, n_points)
    prep = chaine.preparer(d, m, scene["metaux"], **options)
    CACHE.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(pickle.dumps({"cle": cle, **scene, **prep}))
    return chemin


def preparer_reel(noms, n_points, refaire=False, **options):
    from matseg.etape_c import charger_noms

    suffixe = "".join(f"_{c}-{v}" for c, v in sorted(options.items()))
    chemin = CACHE / ("reel__" + "+".join(noms) + f"_{n_points}{suffixe}.pkl")
    if chemin.exists() and not refaire:
        return chemin
    d, tous, vus, poses = charger_noms(noms, n_points)
    objet = np.concatenate([np.full(len(p[1]), j) for j, p in enumerate(poses)])
    prep = chaine.preparer(d, d["m"] * ECHELLE_RVB, True, **options)
    CACHE.mkdir(parents=True, exist_ok=True)
    scene = {"cle": "reel | " + "+".join(noms), "tous": tous, "vus": vus, "objet": objet, "metaux": True}
    chemin.write_bytes(pickle.dumps({**scene, **prep}))
    return chemin


def charger_prep(chemin):
    return pickle.loads(Path(chemin).read_bytes())


def mesurer(etiquettes, s):
    """ARI sur tous les points, sur les points vus, et le plus faible des ARI par couleur. Fuite : ARI contre la couleur."""
    vrai, couleur = s["vrai"], s["couleur"]
    par_couleur = [aj.ari(etiquettes[couleur == c], vrai[couleur == c]) for c in range(3)]
    return {
        "k_vrai": int(vrai.max()) + 1,
        "k": int(len(np.unique(etiquettes))),
        "ari": round(aj.ari(etiquettes, vrai), 4),
        "ari_vus": round(aj.ari(etiquettes[s["vus"]], vrai[s["vus"]]), 4),
        "ari_couleur_mini": round(min(par_couleur), 4),
        "ari_contre_couleur": round(aj.ari(etiquettes, couleur), 4),
    }


def _un(args):
    cle, n_points, options = args
    return str(preparer(cle, n_points, **options))


def tout_preparer(cles, n_points=5000, procs=4, **options):
    with ProcessPoolExecutor(procs) as pool:
        return list(pool.map(_un, [(c, n_points, options) for c in cles]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--familles", nargs="+", default=["e011", "e012", "hf", "hfs"])
    ap.add_argument("--points", type=int, default=5000)
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--sortie", type=Path, default=Path("runs/E015_banc"))
    ap.add_argument("--nom", default="reference")
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    cles = [c for c, (f, _) in plan().items() if f in a.familles]
    resultats = {}
    for cle, chemin in zip(cles, tout_preparer(cles, a.points, a.procs)):
        s = charger_prep(chemin)
        r = chaine.etiqueter(s, s["tous"], s["vus"])
        resultats[cle] = {**mesurer(r["par_lam"][chaine.LAM], s), "k_avant_elagage": r["k_avant_elagage"], "materiaux": r["materiaux"]}
        print(cle, json.dumps(resultats[cle], ensure_ascii=False), flush=True)
    (a.sortie / f"{a.nom}.json").write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")
