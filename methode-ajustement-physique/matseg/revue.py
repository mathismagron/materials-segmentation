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


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sortie", type=Path, default=Path("runs/E015_revue"))
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    resultats = {"sigma_et_normales": {}, "nombre": {}, "unaire": {}, "lam_et_elagage": {}, "graphe": {}}

    def noter(bloc, cle, valeur):
        resultats[bloc][cle] = valeur
        print(bloc, cle, json.dumps(valeur, ensure_ascii=False), flush=True)
        (a.sortie / "revue.json").write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")

    for objet, tier in (("rock", "d8"), ("moka_pot", "d8"), ("lego", "d8"), ("sneakers", "d4")):
        noter("graphe", f"{objet} {tier}", essai_graphe(objet, tier))
    for cle, (famille, _) in banc.plan().items():
        s = banc.charger_prep(banc.preparer(cle))
        noter("nombre", cle, essai_nombre(s))
        noter("unaire", cle, essai_unaire(s))
        noter("lam_et_elagage", cle, essai_lam_et_elagage(s))
    for cle in [c for c, (f, _) in banc.plan().items() if f == "hf"]:
        noter("sigma_et_normales", cle, essai_sigma(cle))
