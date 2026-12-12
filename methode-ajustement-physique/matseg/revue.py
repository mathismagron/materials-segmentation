"""E015 : petits essais de la revue critique, maillon par maillon, sur les scènes du banc déjà préparées.

Chaque essai répond à une question fermée sur un maillon de `chaine.py`. Rien n'est réglé ici.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from matseg import ajustement as aj
from matseg import banc, chaine
from matseg.diffus import SIGMAS, affiner_normales, normales
from matseg.mesures import normer


def ecart_deg(a, b):
    return np.degrees(np.arccos(np.clip((a * b).sum(1), -1, 1)))


def essai_sigma(cle):
    """La rugosité de diffus retenue par le résidu est-elle celle qui donne les meilleures normales ?"""
    famille, params = banc.plan()[cle]
    d, m, s = banc.construire(famille, params)
    dd = {**d, "m": m}
    erreurs = {str(sg): round(float(np.median(ecart_deg(affiner_normales(dd, sg), s["n"]))), 3) for sg in SIGMAS[:4]}
    n, _ = normales(d, m, chaine.choisir_sigma(d, m))
    e = ecart_deg(n, s["n"])
    vrai, couleur = s["vrai"][s["vus"]], s["couleur"][s["vus"]]
    return {
        "ecart_median_par_sigma_deg": erreurs,
        "sigma_retenu": chaine.choisir_sigma(d, m),
        "ecart_maillage_deg": round(float(np.median(ecart_deg(d["n0"], s["n"]))), 3),
        "ecart_chaine_deg": {"median": round(float(np.median(e)), 3), "p90": round(float(np.percentile(e, 90)), 3)},
        "ecart_median_par_materiau_deg": [round(float(np.median(e[vrai == j])), 3) for j in range(vrai.max() + 1)],
        "ecart_median_par_couleur_deg": [round(float(np.median(e[couleur == c])), 3) for c in range(3)],
        "part_au_dela_de_3_deg_par_couleur": [round(float((e[couleur == c] > 3).mean()), 3) for c in range(3)],
    }


def plage_du_seuil(gains, k_vrai):
    """Intervalle du gain minimal qui donne le bon nombre de matériaux avec la règle « premier gain trop faible »."""
    haut = min(gains[: k_vrai - 1], default=np.inf)
    bas = gains[k_vrai - 1] if k_vrai - 1 < len(gains) else 0.0
    return [round(float(bas), 4), round(float(haut), 4)]


def essai_nombre(s, k_maxs=(4, 6, 8)):
    """Le seuil de gain dépend-il du nombre maximal de matériaux, et quelle plage de seuil donne le bon nombre ?"""
    assez = s["n_mesures"] >= chaine.MESURES_MINI
    sortie = {}
    for k_max in k_maxs:
        etapes = aj.regrouper(s["cout"][assez], k_max)
        totaux = np.array([e[2] for e in etapes])
        gains = ((totaux[:-1] - totaux[1:]) / totaux[-1]).tolist()
        sortie[str(k_max)] = {"gains": np.round(gains[:5], 4).tolist(), "plage_juste": plage_du_seuil(gains, int(s["vrai"].max()) + 1)}
    return sortie


def essai_unaire(s):
    """Le coût en nats est-il calibré ? Marge des points mal étiquetés avant la coupe."""
    r = chaine.etiqueter(s, s["tous"], s["vus"])
    choisis_k = r["k_avant_elagage"]
    assez = s["n_mesures"] >= chaine.MESURES_MINI
    etapes = aj.regrouper(s["cout"][assez], chaine.K_MAX)
    choisis = etapes[choisis_k - 1][1]
    matrice = s["cout"].matrice(choisis) if isinstance(s["cout"], aj.Couts) else s["cout"][:, choisis]
    u = aj.vraisemblance(matrice, s["n_mesures"])
    if u.shape[1] < 2:
        return None
    brut = u.argmin(1)
    marge = np.sort(u, 1)[:, 1]
    vrai = s["vrai"][s["vus"]]
    table = np.zeros((u.shape[1], vrai.max() + 1))
    np.add.at(table, (brut, vrai), 1)
    faux = table.argmax(1)[brut] != vrai
    return {
        "part_mal_etiquetes_avant_coupe": round(float(faux.mean()), 4),
        "marge_mediane_nats": {"justes": round(float(np.median(marge[~faux])), 1), "faux": round(float(np.median(marge[faux])), 1) if faux.any() else None},
        "part_des_faux_a_plus_de_10_nats": round(float((marge[faux] > 10).mean()), 3) if faux.any() else None,
        "part_des_faux_a_plus_de_30_nats": round(float((marge[faux] > 30).mean()), 3) if faux.any() else None,
    }


def essai_lam_et_elagage(s, lams=(0.3, 1.0, 3.0, 10.0, 30.0)):
    r = chaine.etiqueter(s, s["tous"], s["vus"], lams=lams)
    return {
        "ari_par_lam": {str(lam): round(aj.ari(e, s["vrai"]), 4) for lam, e in r["par_lam"].items()},
        "ari_sans_coupe": round(aj.ari(r["brut"], s["vrai"]), 4),
        "k_avant_elagage": r["k_avant_elagage"],
        "k": r["k"],
    }


def essai_graphe(objet, tier, n_points=5000, voisins=chaine.VOISINS):
    """Part des arêtes du graphe des plus proches voisins qui relient deux faces opposées ou éloignées sur la surface."""
    from matseg.mesures import charger_table, dossier_table
    from matseg.tous_les_points import tirage

    t = charger_table(dossier_table(objet, tier, 50000))
    sortie = {}
    for n in (n_points, 50000):
        tires = tirage(t, n)
        p, nrm = np.asarray(t["points"])[tires].astype(float), normer(np.asarray(t["normales"])[tires].astype(float))
        i, j = aj.graphe_voisins(p, voisins).nonzero()
        cos = (nrm[i] * nrm[j]).sum(1)
        longueur = np.linalg.norm(p[i] - p[j], axis=1)
        sortie[str(n)] = {
            "aretes": int(len(i) // 2),
            "part_normales_opposees": round(float((cos < 0).mean()), 5),
            "part_normales_a_plus_de_60_deg": round(float((cos < 0.5).mean()), 5),
            "longueur_mediane_mm": round(float(np.median(longueur)), 3),
        }
    return sortie


def essai_pics(cas, n_points=20000):
    """Sur une sphère de calibration, normales exactes : mesure sur diffus de Lambert selon l'angle au reflet."""
    from matseg.diffus import charger, prediction
    from matseg.echelle import ECHELLE_RVB
    from matseg.mesures import charger_table
    from matseg.spheres import dossier_table_sphere

    d = charger(charger_table(dossier_table_sphere(cas, n_points)), n_points)
    n0 = d["n0"]
    h = normer(d["l"] + d["v"][:, None])
    theta = np.degrees(np.arccos(np.clip(np.einsum("nki,ni->nk", h, n0[d["i"]]), -1, 1)))
    p, gris = prediction(d, n0, 0.0), d["m"].mean(-1)
    point = np.broadcast_to(d["i"][:, None], p.shape)
    loin = (d["drapeaux"] == 0) & (theta > 20) & (p > 0.1)
    a = np.bincount(point[loin], (gris * p)[loin], len(n0)) / np.maximum(np.bincount(point[loin], (p * p)[loin], len(n0)), 1e-30)
    rapport = gris / np.maximum(a[d["i"]][:, None] * p, 1e-30)
    sature = (d["drapeaux"] & 4) > 0
    valable = ((d["drapeaux"] & ~np.uint8(4)) == 0) & (p > 0.2) & (a[d["i"]][:, None] > 0)
    bornes, sortie = [0, 0.5, 1, 1.5, 2, 3, 5, 10, 20, 40], {"mesures_saturees": int(sature.sum())}
    for bas, haut in zip(bornes[:-1], bornes[1:]):
        z = valable & (theta >= bas) & (theta < haut)
        sortie[f"{bas} a {haut} deg"] = {
            "mesures": int(z.sum()),
            "points": int(len(np.unique(point[z]))),
            "rapport_median": round(float(np.median(rapport[z])), 3),
            "rapport_max": round(float(rapport[z].max()), 2),
            "part_saturee": round(float(sature[z].mean()), 3),
        }
    m = d["m"] * ECHELLE_RVB
    n, _ = normales(d, m, chaine.choisir_sigma(d, m))
    e = ecart_deg(n, n0)
    sortie["ecart_normale_chaine_exacte_deg"] = {"median": round(float(np.median(e)), 2), "p90": round(float(np.percentile(e, 90)), 2)}
    return sortie


def essai_ecarts(objet, tier, n_points=8000):
    """Sur un objet réel : écart au diffus selon l'angle, et part des mesures valides très en dessous de la prédiction."""
    from matseg.diffus import charger, prediction
    from matseg.mesures import charger_table, dossier_table
    from matseg.spheres import dossier_table_sphere

    if objet.startswith("sphere_"):
        d = charger(charger_table(dossier_table_sphere(objet.split("_")[1], 20000)), 20000)
        n, sigma = d["n0"], 0.0
    else:
        d = charger(charger_table(dossier_table(objet, tier, 50000)), n_points)
        sigma = chaine.choisir_sigma(d, d["m"])
        n = affiner_normales(d, sigma)
    nl, nv, nh = aj.angles(d, n)
    theta = np.degrees(np.arccos(np.clip(nh, -1, 1)))
    p, gris = prediction(d, n, sigma), d["m"].mean(-1)
    point = np.broadcast_to(d["i"][:, None], p.shape)
    base = (d["drapeaux"] == 0) & (theta > 20) & (nl > 0.2) & (nv > 0.2)
    a = np.bincount(point[base], (gris * p)[base], len(n)) / np.maximum(np.bincount(point[base], (p * p)[base], len(n)), 1e-30)
    r = gris / np.maximum(a[d["i"]][:, None] * p, 1e-30)
    bon = base & (a[d["i"]][:, None] > np.percentile(a[a > 0], 20))
    nvb = np.broadcast_to(nv, nl.shape)
    x = r[bon]
    return {
        "sigma": sigma,
        "rapport_median_selon_nl": {f"{b:.1f}": round(float(np.median(r[bon & (nvb > 0.6) & (nl >= b) & (nl < b + 0.1)])), 3) for b in np.arange(0.2, 1.0, 0.1)},
        "rapport_median_selon_nv": {f"{b:.1f}": round(float(np.median(r[bon & (nl > 0.6) & (nvb >= b) & (nvb < b + 0.1)])), 3) for b in np.arange(0.2, 1.0, 0.1)},
        "part_sous_0,3": round(float((x < 0.3).mean()), 4),
        "part_sous_0,5": round(float((x < 0.5).mean()), 4),
        "part_au_dessus_de_2": round(float((x > 2).mean()), 4),
        "ecart_type_robuste": round(float(1.4826 * np.median(np.abs(x - np.median(x)))), 3),
    }


ABLATIONS = {
    "tout dans la famille": {"ombres_manquees": 0.0, "part_lisse": 0.0, "beckmann": False, "fresnel": False, "chute_rasante": 0.0},
    "famille + normales correlees": {"ombres_manquees": 0.0, "beckmann": False, "fresnel": False, "chute_rasante": 0.0},
    "famille + lobe de beckmann": {"ombres_manquees": 0.0, "part_lisse": 0.0, "fresnel": False, "chute_rasante": 0.0},
    "famille + fresnel": {"ombres_manquees": 0.0, "part_lisse": 0.0, "beckmann": False, "chute_rasante": 0.0},
    "famille + diffus cale sur la boule": {"ombres_manquees": 0.0, "part_lisse": 0.0, "beckmann": False, "fresnel": False},
    "famille + diffus d'ashikhmin et shirley": {"ombres_manquees": 0.0, "part_lisse": 0.0, "beckmann": False, "fresnel": False, "diffus_as": True},
    "famille + 1 % d'ombres manquees": {"part_lisse": 0.0, "beckmann": False, "fresnel": False, "chute_rasante": 0.0},
    "controle complet": {},
}


def essai_ablation(nom, revisee=False):
    """Un seul défaut du contrôle hors famille à la fois, sur la scène à 3 bandes de `rock`."""
    from matseg import hors_famille
    from matseg.etape_b import planter

    d, tous, vus = banc.base("rock", "d8", 5000)
    materiau, couleur = planter(tous, 3)
    defauts = {**hors_famille.DEFAUTS, **ABLATIONS[nom]}
    m = hors_famille.simuler(d, tous[vus], banc.SCENES_HF["bandes"], materiau[vus], couleur[vus], np.random.default_rng(20), defauts)
    s = {"vrai": materiau, "couleur": couleur, "vus": vus}
    if revisee:
        r = chaine.segmenter_revisee(d, m, tous, vus)
        return {**banc.mesurer(r["etiquettes"], s), "retraits": r["retraits"]}
    r = chaine.segmenter(d, m, tous, vus, True)
    return {**banc.mesurer(r["par_lam"][chaine.LAM], s), "gains": r["gains"][:3]}


def essai_graphe_filtre(cle):
    """La chaîne révisée avec et sans les arêtes entre faces opposées, sur une scène du banc déjà préparée."""
    from matseg.mesures import charger_table, dossier_table
    from matseg.tous_les_points import tirage

    s = banc.charger_prep(banc.preparer(cle, version="robuste"))
    objet, tier = banc.plan()[cle][1][:2]
    t = charger_table(dossier_table(objet, tier, 50000))
    normales_tous = normer(np.asarray(t["normales"])[tirage(t, len(s["tous"]))].astype(float))
    sortie = {}
    for nom, n in (("sans_filtre", None), ("avec_filtre", normales_tous)):
        r = chaine.etiqueter_par_energie(s, s["tous"], s["vus"], normales_tous=n)
        sortie[nom] = {"k": r["k"], "ari": round(aj.ari(r["etiquettes"], s["vrai"]), 4)}
    return sortie


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("essais", nargs="*", default=["graphe", "banc", "sigma", "pics", "ecarts", "ablation"])
    ap.add_argument("--sortie", type=Path, default=Path("runs/E015_revue"))
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    chemin = a.sortie / "revue.json"
    resultats = json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}

    def noter(bloc, cle, valeur):
        resultats.setdefault(bloc, {})[cle] = valeur
        print(bloc, cle, json.dumps(valeur, ensure_ascii=False), flush=True)
        chemin.write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")

    if "graphe" in a.essais:
        for objet, tier in (("rock", "d8"), ("moka_pot", "d8"), ("lego", "d8"), ("sneakers", "d4")):
            noter("graphe", f"{objet} {tier}", essai_graphe(objet, tier))
    if "banc" in a.essais:
        for cle in banc.plan():
            s = banc.charger_prep(banc.preparer(cle))
            noter("nombre", cle, essai_nombre(s))
            noter("unaire", cle, essai_unaire(s))
            noter("lam_et_elagage", cle, essai_lam_et_elagage(s))
    if "sigma" in a.essais:
        for cle in [c for c, (f, _) in banc.plan().items() if f == "hf"]:
            noter("sigma_et_normales", cle, essai_sigma(cle))
    if "pics" in a.essais:
        for cas in ("lambertian", "specular"):
            noter("pics", f"sphere {cas}", essai_pics(cas))
    if "ecarts" in a.essais:
        for objet, tier in (("sphere_lambertian", ""), ("sphere_specular", ""), ("rock", "d8"), ("lego", "d8"), ("moka_pot", "d8")):
            noter("ecarts", f"{objet} {tier}".strip(), essai_ecarts(objet, tier))
    if "ablation" in a.essais:
        for nom in ABLATIONS:
            noter("ablation", nom, essai_ablation(nom))
    if "graphe_filtre" in a.essais:
        for cle in banc.plan():
            noter("graphe_filtre", cle, essai_graphe_filtre(cle))
    if "ablation_revisee" in a.essais:
        for nom in ABLATIONS:
            noter("ablation_revisee", nom, essai_ablation(nom, revisee=True))
