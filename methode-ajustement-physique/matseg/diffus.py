"""Modèle mat amélioré : diffus rugueux (Oren-Nayar) et normale affinée par point sur toutes les vues.

Sert à vérifier la chaîne plus finement que le modèle de Lambert, et à dire d'où vient l'écart qui reste.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from matseg.mesures import N_LED, charger_table, dossier_table, normer
from matseg.verification import HORS_REFLET, QUANTILES

SIGMAS = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]  # rugosité du diffus, en radians


def charger(t, n_points, graine=0):
    """Mesures d'un tirage de points, en mémoire. Reconstruit la direction de vue de chaque observation."""
    debut = np.asarray(t["debut"])
    points = np.sort(np.random.default_rng(graine).choice(len(debut) - 1, min(n_points, len(debut) - 1), replace=False))
    lignes = np.concatenate([np.arange(debut[i], debut[i + 1]) for i in points])
    d = {k: np.asarray(t[k])[lignes] for k in ("obs_point", "obs_pose", "drapeaux", "nh", "angle_lh")}
    d["l"] = np.asarray(t["l"])[lignes].astype(np.float32)
    d["m"] = np.asarray(t["rvb_E"])[lignes].astype(np.float32)
    vus, d["i"] = np.unique(d["obs_point"], return_inverse=True)  # un point jamais vu n'a pas d'observation
    d["n0"] = np.asarray(t["normales"])[vus].astype(np.float64)
    # l·v = cos(2 × angle entre l et h) pour les 30 LED : la vue v s'en déduit par moindres carrés
    lv = np.cos(np.radians(2.0 * d["angle_lh"])).astype(np.float32)
    A = np.einsum("nki,nkj->nij", d["l"], d["l"]).astype(np.float64)
    b = np.einsum("nki,nk->ni", d["l"], lv).astype(np.float64)
    d["v"] = normer(np.linalg.solve(A, b[..., None])[..., 0])
    d["lv"] = lv
    d["ok"] = (d["drapeaux"] == 0) & (d["nh"] < np.cos(np.radians(HORS_REFLET)))
    return d


def oren_nayar(nl, nv, lv, sigma):
    """Facteur du diffus rugueux d'Oren-Nayar (forme courante), à multiplier par n·l. Vaut 1 pour sigma = 0."""
    s2 = sigma * sigma
    a, b = 1.0 - 0.5 * s2 / (s2 + 0.33), 0.45 * s2 / (s2 + 0.09)
    return a + b * np.clip(lv - nl * nv, 0, None) / np.maximum(np.maximum(nl, nv), 1e-3)


def _par_point(d, x, poids):
    return np.bincount(np.broadcast_to(d["i"][:, None], x.shape)[poids], x[poids], len(d["n0"]))


def prediction(d, n, sigma):
    """n·l × facteur de diffus, pour une normale par point. Nul quand la LED passe derrière la surface."""
    nl = np.einsum("nki,ni->nk", d["l"], n[d["i"]])
    nv = np.clip((d["v"] * n[d["i"]]).sum(1), 1e-3, None)[:, None]
    return np.clip(nl, 0, None) * oren_nayar(np.clip(nl, 0, None), nv, d["lv"], sigma)


def affiner_normales(d, sigma, tours=3, selection=None):
    """Normale par point par stéréophotométrie sur toutes ses vues, le facteur de diffus étant retiré à chaque tour."""
    ok = d["ok"] if selection is None else d["ok"] & selection[:, None]
    gris, n = d["m"].mean(-1).astype(np.float64), d["n0"].copy()
    for _ in range(tours):
        nl = np.einsum("nki,ni->nk", d["l"], n[d["i"]])
        nv = np.clip((d["v"] * n[d["i"]]).sum(1), 1e-3, None)[:, None]
        f = oren_nayar(np.clip(nl, 0, None), nv, d["lv"], sigma)
        w = ok & (nl > 0.05)
        A, b = np.zeros((len(n), 3, 3)), np.zeros((len(n), 3))
        for a in range(3):
            b[:, a] = _par_point(d, gris / f * d["l"][..., a], w)
            for c in range(a, 3):
                A[:, a, c] = A[:, c, a] = _par_point(d, d["l"][..., a] * d["l"][..., c], w)
        A += 1e-6 * np.trace(A, axis1=1, axis2=2)[:, None, None] * np.eye(3) + 1e-12 * np.eye(3)
        nouveau = normer(np.linalg.solve(A, b[..., None])[..., 0] + 1e-30)
        n = np.where(np.isfinite(nouveau).all(1, keepdims=True) & ((nouveau * d["n0"]).sum(1, keepdims=True) > 0.5), nouveau, n)
    return n


def residu(d, pred, echelle_par_vue=False, mini=30):
    """Par point : couleur ajustée par canal, puis part des mesures que le modèle n'explique pas."""
    ok = d["ok"] & (pred > 0)
    if echelle_par_vue:
        gris = d["m"].mean(-1)
        s = (gris * pred * ok).sum(1) / np.maximum((pred * pred * ok).sum(1), 1e-30)
        pred = pred * s[:, None]
    pp = _par_point(d, pred * pred, ok)
    smm = sum(_par_point(d, d["m"][..., c].astype(np.float64) ** 2, ok) for c in range(3))
    explique = sum(_par_point(d, d["m"][..., c] * pred, ok) ** 2 for c in range(3))
    n = _par_point(d, np.ones_like(pred), ok)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.sqrt(np.clip(smm - explique / pp, 0, None) / smm)
    return np.where(n >= mini, r, np.nan)


def gains_par_led(d, pred):
    """Médiane de mesure / prédiction pour chaque LED, la couleur du point étant ajustée. Attendu : 1 partout."""
    ok = d["ok"] & (pred > 0.2)
    gris = d["m"].mean(-1)
    couleur = _par_point(d, gris * pred, ok) / np.maximum(_par_point(d, pred * pred, ok), 1e-30)
    rapport = gris / np.maximum(couleur[d["i"]][:, None] * pred, 1e-30)
    return np.array([np.median(rapport[:, k][ok[:, k]]) if ok[:, k].any() else np.nan for k in range(N_LED)])


def analyser(objet, tier, table_points, n_points=10000):
    d = charger(charger_table(dossier_table(objet, tier, table_points)), n_points)
    q = lambda r: np.nanpercentile(r, QUANTILES).round(4).tolist()
    sortie = {"points": int(len(d["n0"])), "residu_quantiles": {}}
    sortie["residu_quantiles"]["lambert, normale du maillage"] = q(residu(d, prediction(d, d["n0"], 0.0)))
    essais = {s: affiner_normales(d, s) for s in SIGMAS}
    medianes = {s: float(np.nanmedian(residu(d, prediction(d, n, s)))) for s, n in essais.items()}
    sigma = min(medianes, key=medianes.get)
    n = essais[sigma]
    sortie["residu_median_selon_sigma"] = {str(s): round(m, 4) for s, m in medianes.items()}
    sortie["sigma"] = sigma
    sortie["residu_quantiles"]["diffus rugueux, normale du maillage"] = q(residu(d, prediction(d, d["n0"], sigma)))
    sortie["residu_quantiles"]["lambert, normale affinee"] = q(residu(d, prediction(d, essais[0.0], 0.0)))
    pred = prediction(d, n, sigma)
    sortie["residu_quantiles"]["diffus rugueux, normale affinee"] = q(residu(d, pred))
    sortie["residu_quantiles"]["idem, echelle libre par vue (plancher)"] = q(residu(d, pred, echelle_par_vue=True))
    ecart = np.degrees(np.arccos(np.clip((n * d["n0"]).sum(1), -1, 1)))
    sortie["ecart_normale_affinee_maillage_deg"] = np.percentile(ecart, QUANTILES).round(2).tolist()
    # la normale affinée est-elle reproductible ? deux moitiés de vues indépendantes
    pair = d["obs_pose"] % 2 == 0
    a, b = affiner_normales(d, sigma, selection=pair), affiner_normales(d, sigma, selection=~pair)
    entre = np.degrees(np.arccos(np.clip((a * b).sum(1), -1, 1)))
    sortie["ecart_normale_entre_deux_moities_de_vues_deg"] = np.percentile(entre, QUANTILES).round(2).tolist()
    for nom, p in (("lambert, normale du maillage", prediction(d, d["n0"], 0.0)), ("diffus rugueux, normale affinee", pred)):
        g = gains_par_led(d, p)
        sortie.setdefault("gain_par_led", {})[nom] = {
            "anneaux": [round(float(np.nanmean(g[i : i + 10])), 4) for i in (0, 10, 20)],
            "dispersion": round(float(np.nanstd(g)), 4),
            "valeurs": np.round(g, 3).tolist(),
        }
    return sortie


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--objet", default="rock")
    p.add_argument("--tier", default="d8")
    p.add_argument("--table", type=int, default=50000, help="taille de la table déjà construite")
    p.add_argument("--points", type=int, default=10000, help="points tirés dans la table")
    p.add_argument("--sortie", default="runs/E008_diffus")
    a = p.parse_args()
    r = analyser(a.objet, a.tier, a.table, a.points)
    Path(a.sortie).mkdir(parents=True, exist_ok=True)
    chemin = Path(a.sortie) / f"diffus_{a.objet}.json"
    chemin.write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(r, indent=1, ensure_ascii=False))
    print(chemin)


if __name__ == "__main__":
    main()
