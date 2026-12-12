"""E007, étape A : ce que le dôme permet de distinguer, avec la géométrie seule."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from matseg.mesures import LED_EXCLUE, NL_NEGATIF, OMBRE, charger_scene, charger_table, dossier_table

SEUILS = [2, 5, 10, 15, 20]
NOMBRES_DE_VUES = [1, 2, 4, 8, 16]
IDENTIFIABLE = {"seuil_deg": 10, "mesures_dans_le_reflet": 2, "seuil_hors_reflet_deg": 20, "mesures_hors_reflet": 30}
BLEUS = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96", "#0e3d7e"]
ENCRE, ENCRE_2, GRILLE = "#191919", "#666666", "#e7e7e7"


def demi_largeur_ggx(alpha, niveau=0.5):
    """Angle normale-bissectrice, en degrés, où le lobe GGX tombe à `niveau` fois son pic. nan s'il n'y tombe jamais."""
    s = niveau**-0.5
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.degrees(np.arctan(alpha * np.sqrt((s - 1) / (1 - s * np.square(alpha)))))


def alpha_de_demi_largeur(theta_deg, niveau=0.5):
    s, t2 = niveau**-0.5, np.tan(np.radians(theta_deg)) ** 2
    return np.sqrt(t2 / (s - 1 + s * t2))


def demi_largeur_ggx_numerique(alpha, niveau=0.5):
    theta = np.linspace(0, np.pi / 2, 400001)
    D = alpha**2 / (np.pi * (np.cos(theta) ** 2 * (alpha**2 - 1) + 1) ** 2)
    return np.degrees(np.interp(-niveau, -D / D[0], theta))


def reflet_sur_diffus(alpha, albedo, theta_d_deg=16.0, f0=0.04):
    """Pic du reflet GGX (Fresnel de Schlick, masquage de Smith) rapporté au diffus de Lambert, lumière à 2 theta_d de la vue."""
    c = np.cos(np.radians(theta_d_deg))
    fresnel = f0 + (1 - f0) * (1 - c) ** 5
    g1 = 2 / (1 + np.sqrt(1 + alpha**2 * (1 / c**2 - 1)))
    return fresnel * g1**2 / (4 * np.pi * alpha**2 * c**2) / (albedo / np.pi)


def bruit(scene, t):
    """Images noires dans le masque, et différences entre pixels voisins d'images éclairées, rapportées au signal."""
    niveau, ecart, sigma = [], [], []
    for k in range(len(scene.C)):
        noire, masque = scene.noire(k), scene.masque(k)
        niveau.append(noire[masque].mean(0))
        ecart.append(noire[masque].std(0))
        voisins = masque[:, 1:] & masque[:, :-1]
        d = (noire[:, 1:] - noire[:, :-1])[voisins]
        sigma.append(1.4826 * np.median(np.abs(d - np.median(d, 0)), 0) / np.sqrt(2))
    relatif = []
    for k in range(0, len(scene.C), 12):
        masque = scene.masque(k)
        voisins = masque[:, 1:] & masque[:, :-1]
        for led in (2, 14, 27):
            image = scene.image(k, led).mean(-1)
            d = (image[:, 1:] - image[:, :-1])[voisins] / np.maximum(image[:, 1:] + image[:, :-1], 1e-6)[voisins] * 2
            relatif.append(1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2))
    gris = np.asarray(t["rvb"]).mean(-1)[np.asarray(t["drapeaux"]) == 0]
    signal = np.percentile(gris, [5, 50, 95])
    sigma_noir = float(np.sqrt((np.median(sigma, 0) ** 2).sum()) / 3)
    return {
        "noire_niveau_rvb": np.median(niveau, 0).tolist(),
        "noire_ecart_type_rvb": np.median(ecart, 0).tolist(),
        "noire_bruit_rvb": np.median(sigma, 0).tolist(),
        "noire_bruit_gris": sigma_noir,
        "signal_valide_p5_p50_p95": signal.tolist(),
        "signal_sur_bruit_p5_p50_p95": (signal / sigma_noir).tolist(),
        "niveau_noir_sur_signal_median": float(np.median(niveau, 0).mean() / signal[1]),
        "eclairee_bruit_relatif_borne_haute": float(np.median(relatif)),
    }


def analyser(t, tirages=200, graine=0):
    drapeaux = np.asarray(t["drapeaux"])
    valide = (drapeaux & (OMBRE | NL_NEGATIF | LED_EXCLUE)) == 0
    theta_h = np.degrees(np.arccos(np.clip(np.asarray(t["nh"]), -1, 1)))
    theta_d = np.asarray(t["angle_lh"])
    point, pose = np.asarray(t["obs_point"]), np.asarray(t["obs_pose"])
    n_points, n_poses = len(t["points"]), t["meta"]["n_poses"]

    mini = np.full((n_points, n_poses), np.inf, np.float32)
    mini[point, pose] = np.where(valide, theta_h, np.inf).min(1)
    vu = np.zeros((n_points, n_poses), bool)
    vu[point, pose] = True
    angles = np.linspace(0, 40, 161)

    def part(m, base=None):
        m = np.sort(m if base is None else m[base])
        return np.searchsorted(m, angles) / len(m)

    par_vue = np.stack([part(mini[:, k], vu[:, k]) for k in range(n_poses)])
    rng = np.random.default_rng(graine)
    courbes, courbes_vus = {}, {}
    for n in NOMBRES_DE_VUES:
        c, cv = [], []
        for _ in range(tirages):
            vues = rng.choice(n_poses, n, replace=False)
            c.append(part(mini[:, vues].min(1)))
            cv.append(part(mini[:, vues].min(1), vu[:, vues].any(1)))
        courbes[n], courbes_vus[n] = np.mean(c, 0), np.mean(cv, 0)
    courbes[n_poses] = courbes_vus[n_poses] = part(mini.min(1))

    def aux_seuils(courbe):
        return {str(s): round(float(np.interp(s, angles, courbe)), 4) for s in SEUILS}

    compte = {s: np.bincount(point, (valide & (theta_h < s)).sum(1), n_points) for s in SEUILS}
    loin = np.bincount(point, (valide & (theta_h >= IDENTIFIABLE["seuil_hors_reflet_deg"])).sum(1), n_points)
    assez_loin = loin >= IDENTIFIABLE["mesures_hors_reflet"]
    identifiables = (compte[IDENTIFIABLE["seuil_deg"]] >= IDENTIFIABLE["mesures_dans_le_reflet"]) & assez_loin
    par_point = np.bincount(point, valide.sum(1), n_points)
    proches_vue = (valide & (theta_h < IDENTIFIABLE["seuil_deg"])).sum(1)

    resultats = {
        "points": n_points,
        "points_jamais_vus": float((~vu.any(1)).mean()),
        "part_des_mesures": {
            "valides": float(valide.mean()),
            "ombre_portee": float(((drapeaux & OMBRE) > 0).mean()),
            "nl_negatif": float(((drapeaux & NL_NEGATIF) > 0).mean()),
            "led_exclue": float(((drapeaux & LED_EXCLUE) > 0).mean()),
            "saturees": float(((drapeaux & 4) > 0).mean()),
        },
        "une_vue_moyenne": aux_seuils(par_vue.mean(0)),
        "une_vue_mini": aux_seuils(par_vue.min(0)),
        "une_vue_maxi": aux_seuils(par_vue.max(0)),
        "n_vues_sur_toute_la_surface": {str(n): aux_seuils(c) for n, c in courbes.items()},
        "n_vues_sur_les_points_vus": {str(n): aux_seuils(c) for n, c in courbes_vus.items()},
        "mesures_valides_par_point_quantiles_5_25_50_75_95": np.percentile(par_point, [5, 25, 50, 75, 95]).tolist(),
        "points_avec_au_moins_k_mesures_sous_le_seuil": {
            str(s): {str(k): round(float((compte[s] >= k).mean()), 4) for k in (1, 2, 3, 5, 10)} for s in SEUILS
        },
        "identifiables": {
            "definition": IDENTIFIABLE,
            "part_toutes_vues": float(identifiables.mean()),
            "part_assez_de_mesures_hors_reflet": float(assez_loin.mean()),
            "part_une_vue_au_moins_1_mesure": float((proches_vue >= 1).mean()),
            "part_une_vue_au_moins_2_mesures": float((proches_vue >= 2).mean()),
            "part_par_zone": {nom: float(identifiables[np.asarray(t[f"masque_{nom}"])].mean()) for nom in t["meta"]["masques"]},
        },
        "distance_point_led_mm_quantiles_5_50_95": np.percentile(np.asarray(t["d"])[valide], [5, 50, 95]).round(0).tolist(),
        "theta_h_quantiles_1_5_25_50_75_95": np.percentile(theta_h[valide], [1, 5, 25, 50, 75, 95]).round(2).tolist(),
        "theta_d_quantiles_1_5_25_50_75_95_max": np.percentile(theta_d[valide], [1, 5, 25, 50, 75, 95, 100]).round(2).tolist(),
        "part_des_mesures_valides_sous_le_seuil": {str(s): float((theta_h[valide] < s).mean()) for s in SEUILS},
        "ggx": {
            str(a): {
                "demi_largeur_deg": round(float(demi_largeur_ggx(a)), 2),
                "numerique_deg": round(float(demi_largeur_ggx_numerique(a)), 2),
                "largeur_au_dixieme_deg": round(float(demi_largeur_ggx(a, 0.1)), 2),
                "rugosite_blender": round(a**0.5, 3),
                "reflet_sur_diffus_blanc_0.8": round(float(reflet_sur_diffus(a, 0.8)), 3),
                "reflet_sur_diffus_noir_0.04": round(float(reflet_sur_diffus(a, 0.04)), 3),
            }
            for a in (0.05, 0.1, 0.2, 0.3, 0.4, 0.5)
        },
        "alpha_du_seuil": {str(s): round(float(alpha_de_demi_largeur(s)), 3) for s in SEUILS},
    }
    figures = {"angles": angles, "courbes": courbes, "theta_h": theta_h[valide], "theta_d": theta_d[valide], "par_point": par_point}
    detail = {
        "points": np.asarray(t["points"]),
        "normales": np.asarray(t["normales"]),
        "vu": vu,
        "theta_min": mini.min(1),
        "identifiable": identifiables,
    }
    return resultats, figures, detail


def comparer(ici, autre):
    """Écart point par point avec une autre analyse des mêmes points, par exemple à une autre résolution."""
    assert np.allclose(ici["points"], autre["points"])
    angle = np.degrees(np.arccos(np.clip((ici["normales"] * autre["normales"]).sum(1), -1, 1)))
    deux = np.isfinite(ici["theta_min"]) & np.isfinite(autre["theta_min"])
    ecart = np.abs(ici["theta_min"] - autre["theta_min"])[deux]
    meme = ici["identifiable"] == autre["identifiable"]
    return {
        "identifiables_meme_reponse_si_normales_a_moins_de_1_deg": float(meme[angle < 1].mean()),
        "identifiables_meme_reponse_si_normales_a_plus_de_5_deg": float(meme[angle > 5].mean()),
        "part_des_points_a_normales_a_moins_de_1_deg": float((angle < 1).mean()),
        "angle_entre_normales_quantiles_50_90_99": np.percentile(angle, [50, 90, 99]).round(2).tolist(),
        "couples_point_pose_vus_ici": int(ici["vu"].sum()),
        "couples_vus_ici_seulement": float((ici["vu"] & ~autre["vu"]).sum() / ici["vu"].sum()),
        "couples_vus_ailleurs_seulement": float((~ici["vu"] & autre["vu"]).sum() / ici["vu"].sum()),
        "ecart_de_theta_min_quantiles_50_90_99": np.percentile(ecart, [50, 90, 99]).round(2).tolist(),
        "identifiables_meme_reponse": float(meme.mean()),
        "identifiables_ici_seulement": float((ici["identifiable"] & ~autre["identifiable"]).mean()),
        "identifiables_ailleurs_seulement": float((~ici["identifiable"] & autre["identifiable"]).mean()),
    }


def epurer(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#c2c2c2")
    ax.tick_params(colors=ENCRE_2, labelsize=9)
    ax.grid(color=GRILLE, linewidth=0.8)
    ax.set_axisbelow(True)


def etiqueter(ax, x, ys, textes, ecart=5.5):
    """Étiquettes au bout des courbes, écartées pour ne pas se chevaucher."""
    ordre = np.argsort(ys)
    places = np.array(ys, float)[ordre]
    for i in range(1, len(places)):
        places[i] = max(places[i], places[i - 1] + ecart)
    places -= max(0, places[-1] - 99)
    for i, y in zip(ordre, places):
        ax.annotate(textes[i], (x, y), xytext=(6, 0), textcoords="offset points", va="center", fontsize=9, color=ENCRE)


def tracer(resultats, f, sortie, legende):
    fig, (g, d) = plt.subplots(1, 2, figsize=(12, 4.6))
    for couleur, courbe in zip(BLEUS, f["courbes"].values()):
        g.plot(f["angles"], 100 * courbe, color=couleur, linewidth=2)
    fins = [100 * c[-1] for c in f["courbes"].values()]
    etiqueter(g, f["angles"][-1], fins, [f"{n} vue" + ("s" if n > 1 else "") for n in f["courbes"]])
    g.set_xlim(0, 40)
    g.set_ylim(0, 100)
    g.set_xlabel("angle maximal entre la normale et la bissectrice (degrés)", color=ENCRE_2)
    g.set_ylabel("part de la surface (%)", color=ENCRE_2)
    g.set_title("Surface ayant au moins une mesure près du reflet", loc="left", fontsize=11, color=ENCRE, pad=34)
    haut = g.secondary_xaxis("top", functions=(lambda x: x, lambda x: x))
    alphas = [0.1, 0.2, 0.3, 0.4, 0.5]
    haut.set_xticks([float(demi_largeur_ggx(a)) for a in alphas], [str(a).replace(".", ",") for a in alphas])
    haut.set_xlabel("rugosité α du lobe GGX dont c'est la demi-largeur à mi-hauteur", color=ENCRE_2, fontsize=9)
    haut.tick_params(colors=ENCRE_2, labelsize=8)
    haut.spines["top"].set_visible(False)
    epurer(g)

    vues = list(f["courbes"])
    tableau = resultats["n_vues_sur_toute_la_surface"]
    for couleur, s in zip(BLEUS, SEUILS):
        y = [100 * tableau[str(n)][str(s)] for n in vues]
        d.plot(range(len(vues)), y, color=couleur, linewidth=2, marker="o", markersize=5)
    etiqueter(d, len(vues) - 1, [100 * tableau[str(vues[-1])][str(s)] for s in SEUILS], [f"à moins de {s}°" for s in SEUILS])
    d.set_xticks(range(len(vues)), [str(n) for n in vues])
    d.set_xlim(-0.2, len(vues) - 0.8)
    d.set_ylim(0, 100)
    d.set_xlabel("nombre de vues (tirées au hasard, sauf 84)", color=ENCRE_2)
    d.set_title("Même part, selon le nombre de vues", loc="left", fontsize=11, color=ENCRE)
    epurer(d)
    fig.text(0.01, 0.005, f"{legende}. Géométrie seule, mesures valides.", fontsize=8, color=ENCRE_2)
    fig.tight_layout()
    fig.savefig(sortie / "dome_couverture.png", dpi=140)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(13, 3.8))
    series = [
        (f["theta_h"], np.arange(0, 91, 1), "angle normale-bissectrice (degrés)", "Mesures valides selon l'angle au reflet"),
        (f["theta_d"], np.arange(0, 31, 0.5), "angle lumière-bissectrice (degrés)", "Mesures valides selon l'angle lumière-bissectrice"),
        (f["par_point"], np.arange(0, 2001, 40), "mesures valides par point", "Points selon leur nombre de mesures"),
    ]
    for ax, (valeurs, classes, axe, titre) in zip(axes, series):
        ax.hist(valeurs, classes, color=BLEUS[2], weights=np.full(len(valeurs), 100 / len(valeurs)))
        ax.set_xlabel(axe, color=ENCRE_2)
        ax.set_title(titre, loc="left", fontsize=10, color=ENCRE)
        epurer(ax)
    axes[0].set_ylabel("part (%)", color=ENCRE_2)
    fig.tight_layout()
    fig.savefig(sortie / "dome_distributions.png", dpi=140)
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--objet", default="lego")
    ap.add_argument("--tier", default="d8")
    ap.add_argument("--points", type=int, default=50000, help="taille de la table déjà construite")
    ap.add_argument("--sortie", type=Path, default=Path("runs/E007_dome"))
    ap.add_argument("--comparer", type=Path, help="dossier de sortie d'une autre analyse des mêmes points")
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    table = charger_table(dossier_table(a.objet, a.tier, a.points))
    resultats, figures, detail = analyser(table)
    np.savez(a.sortie / "par_point.npz", **detail)
    if a.comparer:
        resultats["comparaison"] = comparer(detail, np.load(a.comparer / "par_point.npz"))
    resultats["bruit"] = bruit(charger_scene(a.objet, a.tier), table)
    meta = table["meta"]
    tracer(resultats, figures, a.sortie, f"{a.objet}, {a.tier}, {meta['n_points']} points, {meta['n_poses']} poses × 30 LED")
    (a.sortie / "dome.json").write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(resultats, indent=1, ensure_ascii=False))
