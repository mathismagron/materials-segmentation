"""E020 : groupes estimés sans morceaux fixes, puis descente au point par fenêtre glissante (E019).

Deux estimateurs des groupes et de leur taux de pics : les modes de l'histogramme des taux de fenêtre (`modes`), et
un mélange de lois binomiales sur les points (`melange`). Méthode et constantes figées dans la fiche E020 du tracker.

    uv run python -m matseg.groupes moka_pot_d8
    uv run python -m matseg.groupes --chimere quartier     # les deux sphères réelles réunies en un seul objet
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np

from matseg import descente, pics

COMPOSANTES_MAX = 4


def modes(f, R, K, plancher):
    """Variante F : taux des groupes, un par mode de l'histogramme des taux de fenêtre.

    `f` : fenêtres de `descente.fenetres`. `R`, `K` : mesures et pics de chaque point, nuls pour un point non vu.
    """
    a = f["avis"]
    if not a.any():
        return np.array([plancher])
    taux = np.maximum(f["K"][a] / f["R"][a], plancher)
    case = np.floor(np.log(taux / plancher) / (0.5 * math.log(pics.RAPPORT)) + 1e-9).astype(int)
    h = np.bincount(case)
    gauche, droite = np.r_[0, h[:-1]], np.r_[h[1:], 0]
    gardes = []
    for j in np.argsort(-h, kind="stable"):
        if h[j] > gauche[j] and h[j] >= droite[j] and all(abs(j - m) >= 2 and h[min(j, m) + 1 : max(j, m)].min() < min(h[j], h[m]) / pics.RAPPORT for m in gardes):
            gardes.append(int(j))
    return np.array([max(K[a][case == j].sum() / max(R[a][case == j].sum(), 1), plancher) for j in sorted(gardes)])


def melange(R, K, plancher, tours=300):
    """Variante P : taux des groupes par un mélange de binomiales sur les points, nombre de composantes par le BIC."""
    z = R > 0
    R, K = R[z].astype(float), K[z].astype(float)
    if len(R) == 0:
        return np.array([plancher])

    def logs(p, t):
        return np.log(p) + K[:, None] * np.log(t) + (R - K)[:, None] * np.log1p(-t)

    meilleur = None
    for k in range(1, COMPOSANTES_MAX + 1):
        t, p = np.clip(np.geomspace(1e-3, 0.3, k) if k > 1 else [K.sum() / R.sum()], 1e-6, 1 - 1e-6), np.full(k, 1 / k)
        for _ in range(tours):
            lg = logs(p, t)
            r = np.exp(lg - lg.max(1, keepdims=True))
            r /= r.sum(1, keepdims=True)
            p = np.clip(r.mean(0), 1e-12, None)
            t = np.clip((r * K[:, None]).sum(0) / np.maximum((r * R[:, None]).sum(0), 1e-12), 1e-6, 1 - 1e-6)
        lg = logs(p, t)
        mx = lg.max(1)
        bic = -2 * float((mx + np.log(np.exp(lg - mx[:, None]).sum(1))).sum()) + (2 * k - 1) * math.log(len(R))
        if meilleur is None or bic < meilleur[0]:
            r = np.exp(lg - mx[:, None])
            meilleur = (bic, t, r / r.sum(1, keepdims=True))
    _, t, r = meilleur
    releves = np.maximum(t, plancher)
    ordre, groupe = np.argsort(releves), np.zeros(len(t), int)
    groupe[ordre] = np.concatenate([[0], np.cumsum(releves[ordre][1:] / releves[ordre][:-1] >= pics.RAPPORT)])
    return np.array([max((r[:, groupe == g] * K[:, None]).sum() / max((r[:, groupe == g] * R[:, None]).sum(), 1e-12), plancher) for g in range(groupe.max() + 1)])


if __name__ == "__main__":
    from matseg import etape_c

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("noms", nargs="*", help="sphere_lambertian, sphere_specular, rock_d8, moka_pot_d8... traités ensemble")
    ap.add_argument("--chimere", choices=descente.CHIMERES + descente.CHIMERES_E020, help="les deux sphères réunies en un objet")
    ap.add_argument("--points", type=int, default=20000)
    ap.add_argument("--sortie", type=Path, default=Path("runs/E020_groupes"))
    from matseg import etape_c
    etape_c.option_verite(ap)
    a = ap.parse_args()
    etape_c.choisir_verite(a)
    a.sortie.mkdir(parents=True, exist_ok=True)
    s = descente.charger_scene(a.noms, a.chimere, a.points)
    noms, tous, vus, c, verite = s["noms"], s["tous"], s["vus"], s["c"], s["verite"]
    R, K = np.zeros(len(tous)), np.zeros(len(tous))
    R[vus], K[vus] = c["R"], c["K"]
    plancher = max(pics.TAUX_PLANCHER, float(c["Kt"].sum() / max(c["Rt"].sum(), 1)))
    f = descente.fenetres(tous, vus, c)
    taux = {"modes": modes(f, R, K, plancher), "melange": melange(R, K, plancher)}
    etiquetages = {nom: np.unique(descente.par_fenetre(tous, vus, c, t, f), return_inverse=True)[1] for nom, t in taux.items()}
    r = {"scene": a.chimere or "+".join(noms), "points": int(len(tous)), "points_a_mesures": int(s["a_mesures"].sum()), "points_avec_avis": int(f["avis"].sum()), "plancher": round(plancher, 6)}
    r["taux_des_groupes"] = {nom: np.round(t, 5).tolist() for nom, t in taux.items()}
    r["etiquetages"] = {nom: descente.juger(e, verite, s["a_mesures"]) for nom, e in etiquetages.items()}
    if noms == ["moka_pot_d8"]:
        brut = {nom: descente.par_fenetre(tous, vus, c, t, f) for nom, t in taux.items()}
        r["part_dans_le_groupe_sans_reflet"] = {nom: {z: round(float((e[m] == 0).mean()), 4) for z, m in descente.zones_moka(tous, verite).items()} for nom, e in brut.items()}
    cle = f"{r['scene']}_{a.points}"
    (a.sortie / f"{cle}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    np.savez(a.sortie / f"{cle}_etiquettes.npz", **etiquetages)
    if a.chimere:
        descente.tracer_chimere(tous, s["repere"], {"vérité": verite, **etiquetages}, a.sortie / f"{cle}.png")
    else:
        for nom, e in etiquetages.items():
            etape_c.tracer(noms, s["poses"], e, [e[s["bornes"][j] : s["bornes"][j + 1]] for j in range(len(noms))], a.sortie / f"{cle}_{nom}.png")
    print(json.dumps(r, ensure_ascii=False))
