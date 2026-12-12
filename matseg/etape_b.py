"""E010, étape B : matériaux pièges plantés sur un vrai objet, mesures simulées aux angles réels de sa table.

Le matériau change par bandes le long d'un axe de l'objet, la couleur le long d'un autre : les deux découpages se
croisent, la couleur ne dit donc rien du matériau. Les matériaux ne diffèrent que par la rugosité de leur reflet.
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.cluster.vq import kmeans2
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree

from matseg import ajustement as aj
from matseg.diffus import SIGMAS, affiner_normales, charger, prediction, residu
from matseg.dome import IDENTIFIABLE
from matseg.mesures import N_LED, OMBRE, charger_scene, charger_table, dossier_table, mesures_pose, normer
from matseg.verification import points_des_pixels

COULEURS = np.array([[0.8, 0.8, 0.8], [0.6, 0.08, 0.08], [0.04, 0.04, 0.04]])
F0 = 0.04  # force du reflet d'un plastique, la même pour tous les matériaux plantés
BRUIT_NOIR = 4e-4  # bruit de l'image noire rapporté à l'éclairement médian (E007)
PROPRE = {"normale_deg": 0.0, "gain": 0.0, "sigma": 0.0, "bruit": 0.0, "burley": 0.0}
REALISTE = {"normale_deg": 5.0, "gain": 0.03, "sigma": 0.3, "bruit": 0.02, "burley": 0.0}
# hors famille : le diffus simulé est celui de Burley, que le modèle ajusté ne contient pas
DEFAUTS = {"propre": PROPRE, "realiste": REALISTE, "hors_famille": {**REALISTE, "sigma": 0.0, "burley": 0.5}}
SCENES = {"piege": [0.1, 0.3, 0.6], "un_seul": [0.2]}
PAIRES = [(0.1, 0.15), (0.1, 0.2), (0.1, 0.3), (0.2, 0.3), (0.2, 0.4), (0.3, 0.45), (0.3, 0.6), (0.4, 0.8)]
NOMBRES_DE_VUES = [1, 4, 16]
RETENU = "diffus libre, affinee, relatif"
PLANCHER = 0.02  # valeur où le bruit additif égale le bruit proportionnel : BRUIT_NOIR / 2 %
RASANT = 0.2
K_MAX = 6
GAINS = [0.02, 0.05, 0.1, 0.2, 0.5]
MESURES_MINI = 30


def planter(points, n_materiaux, n_couleurs=len(COULEURS), ou=None):
    """Bandes d'effectifs égaux le long des deux premiers axes principaux : matériau sur l'un, couleur sur l'autre.

    Les bandes sont définies sur `points`. Avec `ou`, on renvoie les bandes d'autres positions de la même surface.
    """
    centre = points.mean(0)
    axes = np.linalg.svd(points - centre, full_matrices=False)[2][:2]
    t = (points - centre) @ axes.T
    u = t if ou is None else (ou - centre) @ axes.T
    return [np.searchsorted(np.quantile(t[:, a], np.arange(1, n) / n), u[:, a]) for a, n in ((0, n_materiaux), (1, n_couleurs))]


def simuler(d, alphas, materiau, couleur, defauts, rng):
    """Valeurs divisées par l'éclairement, aux angles réels. La vraie normale s'écarte de celle du maillage."""
    n = d["n0"]
    if defauts["normale_deg"]:
        n = normer(n + np.tan(np.radians(defauts["normale_deg"])) / 1.177 * rng.standard_normal(n.shape))
    nl, nv, nh = aj.angles(d, n)
    alpha = np.asarray(alphas)[materiau][d["i"]][:, None]
    mat = aj.diffus(nl, nv, d["lv"], defauts["sigma"])
    if defauts["burley"]:
        f90 = 0.5 + defauts["burley"] * (1 + d["lv"])
        mat = mat * (1 + (f90 - 1) * (1 - np.clip(nl, 0, 1)) ** 5) * (1 + (f90 - 1) * (1 - nv) ** 5)
    m = COULEURS[couleur][d["i"]][:, None, :] * mat[..., None]
    m = m + (F0 * aj.ggx(nl, nv, nh, alpha))[..., None]
    m = m * (1 + defauts["gain"] * rng.standard_normal(N_LED))[None, :, None]
    if defauts["bruit"]:
        m = m * (1 + defauts["bruit"] * rng.standard_normal(m.shape, dtype=np.float32))
        m = m + BRUIT_NOIR * rng.standard_normal(m.shape, dtype=np.float32)
    return m.astype(np.float32)


def modeles_mats(d, m, dans=None):
    """Modèles comparés : normale (maillage ou affinée, E008), rugosité du diffus, diffus libre, plancher, seuil rasant.

    `dans` limite les observations qui servent à affiner les normales, pour l'essai à nombre de vues réduit.
    """
    dd = {**d, "m": m} if dans is None else {**d, "m": m, "ok": d["ok"] & dans[:, None]}
    essais = {s: affiner_normales(dd, s) for s in SIGMAS[:4]}
    sigma = min(essais, key=lambda s: float(np.nanmedian(residu(dd, prediction(dd, essais[s], s)))))
    return {
        "lambert, maillage, absolu": (d["n0"], 0.0, False, None, 0.0),
        "rugueux par objet, affinee, absolu": (essais[sigma], sigma, False, None, 0.0),
        "rugueux par objet, affinee, relatif": (essais[sigma], sigma, False, PLANCHER, RASANT),
        RETENU: (essais[sigma], sigma, True, PLANCHER, RASANT),
    }


def identifiables(d, ok, mesures_mini):
    """Définition de Q18, avec les normales du maillage."""
    theta = np.degrees(np.arccos(np.clip(aj.angles(d, d["n0"])[2], -1, 1)))

    def compter(x):
        return np.bincount(d["i"], (ok & x).sum(1), len(d["n0"]))

    pres = compter(theta < IDENTIFIABLE["seuil_deg"]) >= IDENTIFIABLE["mesures_dans_le_reflet"]
    return pres & (compter(theta >= IDENTIFIABLE["seuil_hors_reflet_deg"]) >= mesures_mini)


def evaluer(d, points, m, materiau, couleur, ok, modele, mesures_mini=MESURES_MINI):
    cout, candidats, teinte = aj.couts(d, m, modele[0], ok, *modele[1:])
    vus = np.bincount(d["i"], ok.sum(1), len(points)) >= mesures_mini
    ident = identifiables(d, ok, mesures_mini)[vus]
    cout, vrai, teinte_vue = cout[vus], materiau[vus], couleur[vus]
    etapes = aj.regrouper(cout, K_MAX)
    etiquettes, choisis, _ = etapes[len(set(materiau)) - 1]
    lisses = aj.lisser(points[vus], cout, choisis)
    par_couleur = kmeans2(np.log(teinte[vus] + 1e-3), len(COULEURS), minit="++", seed=0)[1]
    detail = {"vus": vus, "identifiable": ident, "etiquettes": etiquettes, "lisses": lisses, "par_couleur": par_couleur}
    return detail, {
        "points": int(vus.sum()),
        "part_identifiable": round(float(ident.mean()), 4),
        "ari": round(aj.ari(etiquettes, vrai), 4),
        "ari_identifiables": aj.ari(etiquettes[ident], vrai[ident]),
        "ari_lisse": round(aj.ari(lisses, vrai), 4),
        "ari_lisse_identifiables": aj.ari(lisses[ident], vrai[ident]),
        "ari_identifiables_par_couleur": [aj.ari(etiquettes[ident & (teinte_vue == c)], vrai[ident & (teinte_vue == c)]) for c in range(len(COULEURS))],
        "materiaux_trouves": [[round(float(x), 4) for x in candidats[c]] for c in choisis],
        "residu_par_k": [e[2] for e in etapes],
        "k_estime_selon_le_gain_mini": {str(g): aj.nombre_de_materiaux(etapes, g) for g in GAINS},
        "ari_kmeans_couleur_contre_materiau": round(aj.ari(par_couleur, vrai), 4),
        "ari_kmeans_couleur_contre_couleur": round(aj.ari(par_couleur, couleur[vus]), 4),
    }


def aligner(groupes, vrai, n):
    """Renomme les groupes pour que chacun porte le numéro du matériau qu'il recouvre le mieux (appariement hongrois)."""
    table = np.zeros((max(int(groupes.max()) + 1, n), n))
    np.add.at(table, (groupes, vrai), 1)
    lignes, colonnes = linear_sum_assignment(-table)
    nom = np.zeros(len(table), int)
    nom[lignes] = colonnes
    return nom


def virgule(x):
    return f"{x:.2f}".replace(".", ",")


def tracer(points, materiau, couleur, detail, r, chemin):
    """Vue de l'objet le long de ses deux axes principaux : ce qui est planté, puis ce que chaque méthode retrouve."""
    centres = points - points.mean(0)
    x, y = (centres @ np.linalg.svd(centres, full_matrices=False)[2][:2].T)[detail["vus"]].T
    vrai, serie = materiau[detail["vus"]], np.array(["#257de0", "#f47230", "#00b894"])
    trouve = aligner(detail["etiquettes"], vrai, len(serie))[detail["etiquettes"]]
    faux = trouve != vrai
    hors = faux & ~detail["identifiable"]
    panneaux = [
        ("Couleur plantée", COULEURS[couleur[detail["vus"]]] ** (1 / 2.2)),
        ("Matériau planté", serie[vrai]),
        (f"K-means sur la couleur\nARI {virgule(r['ari_kmeans_couleur_contre_materiau'])}", serie[aligner(detail["par_couleur"], vrai, len(serie))[detail["par_couleur"]]]),
        (f"Ajustement à couleur éliminée\nARI {virgule(r['ari'])} (points identifiables : {virgule(r['ari_identifiables'])})", serie[trouve]),
        (f"Mal classés : {faux.mean():.0%} des points\n({hors.sum() / max(faux.sum(), 1):.0%} d'entre eux non identifiables)", np.where(faux, "#dc3c3d", "#dcdcdc")),
    ]
    fig, axes = plt.subplots(1, len(panneaux), figsize=(3.6 * len(panneaux), 3.9))
    for ax, (titre, teintes) in zip(axes, panneaux):
        ax.scatter(x, y, c=teintes, s=3, linewidths=0)
        ax.set_title(titre, loc="left", fontsize=9, color="#191919")
        ax.set_aspect("equal")
        ax.set_facecolor("#f9f9f9")
        ax.set_xticks([])
        ax.set_yticks([])
        for bord in ax.spines.values():
            bord.set_color("#c2c2c2")
    poignees = [plt.Line2D([], [], marker="o", linestyle="", color=c, label=f"matériau {j + 1}") for j, c in enumerate(serie)]
    poignees.append(plt.Line2D([], [], marker="o", linestyle="", color="#dc3c3d", label="point mal classé"))
    fig.legend(handles=poignees, loc="lower center", ncol=len(poignees), frameon=False, fontsize=9, labelcolor="#666666")
    fig.tight_layout(rect=(0, 0.07, 1, 0.98))
    fig.savefig(chemin, dpi=140)
    plt.close(fig)


def vue(objet, tier, table, sortie, led=2):
    """Une vraie pose : la photo réelle, la scène piège telle que la caméra la verrait, puis ce que chacun retrouve.

    Les images simulées sont une illustration, sans les défauts : normales du maillage, diffus rugueux, reflet GGX.
    Les étiquettes sont celles du point de mesure le plus proche de chaque pixel.
    """
    z = np.load(sortie / f"piege_realiste_{objet}.npz")
    r = json.loads((sortie / f"etape_b_{objet}.json").read_text(encoding="utf-8"))["scenes"][f"piege | realiste | {RETENU}"]
    t = charger_table(dossier_table(objet, tier, table))
    alphas, serie = np.array(SCENES["piege"]), np.array([[0x25, 0x7D, 0xE0], [0xF4, 0x72, 0x30], [0x00, 0xB8, 0x94]]) / 255
    par_pose = np.zeros((t["meta"]["n_poses"], len(alphas)))
    partout = planter(z["points"], len(alphas), ou=np.asarray(t["points"], float))[0]
    np.add.at(par_pose, (np.asarray(t["obs_pose"]), partout[np.asarray(t["obs_point"])]), 1)
    k = int(par_pose.min(1).argmax())

    scene = charger_scene(objet, tier)
    points, normales, n_geo = points_des_pixels(scene, k, t["meta"]["rayon_normale_mm"])
    i, m = mesures_pose(scene, k, points, normales, n_geo)
    materiau, couleur = planter(z["points"], len(alphas), ou=points[i])
    nv, lv = m["nv"][:, None], np.cos(np.radians(2 * m["angle_lh"]))
    eclaire = m["E"] * ((m["drapeaux"] & OMBRE) == 0)
    reflet = F0 * aj.ggx(m["nl"], nv, m["nh"], alphas[materiau][:, None]) * eclaire
    simule = COULEURS[couleur][:, None, :] * (aj.diffus(m["nl"], nv, lv, REALISTE["sigma"]) * eclaire)[..., None] + reflet[..., None]

    vrai = z["materiau"][z["vus"]]
    proche = cKDTree(z["points"][z["vus"]]).query(points[i])[1]
    trouve = serie[aligner(z["etiquettes"], vrai, len(serie))[z["etiquettes"]][proche]]
    par_couleur = serie[aligner(z["par_couleur"], vrai, len(serie))[z["par_couleur"]][proche]]
    trouve = np.where(z["identifiable"][proche][:, None], trouve, 0.45 * trouve + 0.55)
    x, y = np.rint(m["obs_pixel"]).astype(int).T
    cadre = np.s_[y.min() - 8 : y.max() + 9, x.min() - 8 : x.max() + 9]

    def image(valeurs, gain=None):
        toile = np.zeros((scene.hauteur, scene.largeur, 3))
        toile[y, x] = valeurs if gain is None else np.clip(valeurs / gain, 0, 1) ** (1 / 2.2)
        return toile[cadre]

    gain = np.percentile(simule[:, led], 99)
    panneaux = [
        (f"Photo réelle du galet (pose {k}, LED {led})", image(m["rvb"][:, led], np.percentile(m["rvb"][:, led], 99.5))),
        ("Scène piège simulée, même pose, même LED\n3 couleurs croisées avec 3 brillances", image(simule[:, led], gain)),
        ("Le reflet seul, au plus fort des 30 LED\n(connu ici parce que la scène est simulée)", image(np.repeat(reflet.max(1)[:, None], 3, 1), np.percentile(reflet.max(1), 99))),
        ("Vérité : les 3 matériaux plantés", image(serie[materiau])),
        (f"Segmentation par la couleur (k-means)\nARI {virgule(r['ari_kmeans_couleur_contre_materiau'])}", image(par_couleur)),
        (f"Ajustement à couleur éliminée\nARI {virgule(r['ari'])}, et {virgule(r['ari_identifiables'])} sur les points identifiables", image(trouve)),
    ]
    fig, axes = plt.subplots(2, 3, figsize=(13.5, 8.2))
    for ax, (titre, pixels) in zip(axes.ravel(), panneaux):
        ax.imshow(pixels)
        ax.set_title(titre, loc="left", fontsize=10, color="#191919")
        ax.axis("off")
    poignees = [plt.Line2D([], [], marker="s", linestyle="", color=c, label=f"matériau {j + 1} (rugosité {str(a).replace('.', ',')})") for j, (c, a) in enumerate(zip(serie, alphas))]
    poignees.append(plt.Line2D([], [], marker="s", linestyle="", color=0.45 * serie[0] + 0.55, label="teinte claire : point non identifiable"))
    fig.legend(handles=poignees, loc="lower center", ncol=len(poignees), frameon=False, fontsize=9, labelcolor="#666666")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(sortie / f"vue_piege_{objet}.png", dpi=130)
    plt.close(fig)
    return sortie / f"vue_piege_{objet}.png"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--objet", default="rock")
    ap.add_argument("--tier", default="d8")
    ap.add_argument("--table", type=int, default=50000, help="taille de la table déjà construite")
    ap.add_argument("--points", type=int, default=5000, help="points tirés dans la table")
    ap.add_argument("--sortie", type=Path, default=Path("runs/E010_etape_b"))
    ap.add_argument("--vue", action="store_true", help="trace seulement la vue image, à partir des sorties déjà calculées")
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    if a.vue:
        z = np.load(a.sortie / f"piege_realiste_{a.objet}.npz")
        r = json.loads((a.sortie / f"etape_b_{a.objet}.json").read_text(encoding="utf-8"))["scenes"][f"piege | realiste | {RETENU}"]
        tracer(z["points"], z["materiau"], z["couleur"], z, r, a.sortie / f"piege_realiste_{a.objet}.png")
        raise SystemExit(print(vue(a.objet, a.tier, a.table, a.sortie)))

    t = charger_table(dossier_table(a.objet, a.tier, a.table))
    d = charger(t, a.points)
    points = np.asarray(t["points"])[np.unique(d["obs_point"])].astype(float)
    ok = d["drapeaux"] == 0
    rng = np.random.default_rng(0)
    resultats = {"scenes": {}, "un_defaut_a_la_fois": {}, "autres_tirages": {}, "vues": {}, "paires": {}}

    def noter(bloc, cle, valeur):
        resultats[bloc][cle] = valeur
        print(bloc, cle, json.dumps(valeur, ensure_ascii=False), flush=True)
        (a.sortie / f"etape_b_{a.objet}.json").write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")

    for nom, alphas in SCENES.items():
        materiau, couleur = planter(points, len(alphas))
        for niveau, defauts in DEFAUTS.items():
            m = simuler(d, alphas, materiau, couleur, defauts, rng)
            for nom_modele, modele in modeles_mats(d, m).items():
                detail, r = evaluer(d, points, m, materiau, couleur, ok, modele)
                noter("scenes", f"{nom} | {niveau} | {nom_modele}", {"sigma": modele[1], **r})
                if (nom, niveau, nom_modele) == ("piege", "realiste", RETENU):
                    np.savez(a.sortie / f"piege_realiste_{a.objet}.npz", points=points, materiau=materiau, couleur=couleur, **detail)
                    tracer(points, materiau, couleur, detail, r, a.sortie / f"piege_realiste_{a.objet}.png")

    materiau, couleur = planter(points, len(SCENES["piege"]))
    for defaut in ("normale_deg", "gain", "sigma", "bruit"):
        m = simuler(d, SCENES["piege"], materiau, couleur, {**PROPRE, defaut: REALISTE[defaut]}, rng)
        modeles = modeles_mats(d, m)
        for nom_modele in ("rugueux par objet, affinee, absolu", RETENU):
            r = evaluer(d, points, m, materiau, couleur, ok, modeles[nom_modele])[1]
            noter("un_defaut_a_la_fois", f"{defaut} | {nom_modele}", {c: r[c] for c in ("ari_identifiables", "ari")})

    for graine in (1, 2, 3):
        m = simuler(d, SCENES["piege"], materiau, couleur, REALISTE, np.random.default_rng(100 + graine))
        r = evaluer(d, points, m, materiau, couleur, ok, modeles_mats(d, m)[RETENU])[1]
        noter("autres_tirages", str(graine), {c: r[c] for c in ("ari_identifiables", "ari", "k_estime_selon_le_gain_mini", "materiaux_trouves")})

    m = simuler(d, SCENES["piege"], materiau, couleur, REALISTE, rng)
    for n_vues in NOMBRES_DE_VUES:
        essais = []
        for _ in range(5):
            dans = np.isin(d["obs_pose"], rng.choice(int(d["obs_pose"].max()) + 1, n_vues, replace=False))
            modele = modeles_mats(d, m, dans)[RETENU]
            essais.append(evaluer(d, points, m, materiau, couleur, ok & dans[:, None], modele, mesures_mini=10)[1])
        cles = ("points", "part_identifiable", "ari", "ari_identifiables", "ari_lisse", "ari_lisse_identifiables")
        moyennes = {c: [e[c] for e in essais if e[c] is not None] for c in cles}
        noter("vues", str(n_vues), {c: round(float(np.mean(v)), 4) if v else None for c, v in moyennes.items()})

    for paire in PAIRES:
        materiau, couleur = planter(points, 2)
        m = simuler(d, paire, materiau, couleur, REALISTE, rng)
        noter("paires", f"{paire[0]} contre {paire[1]}", evaluer(d, points, m, materiau, couleur, ok, modeles_mats(d, m)[RETENU])[1])
