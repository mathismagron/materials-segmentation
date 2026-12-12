"""Vérifie la chaîne des mesures : accord avec le modèle mat, contre-épreuves, planche réel contre prédit."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from matseg.mesures import (
    LED_EXCLUE,
    N_LED,
    OMBRE,
    charger_scene,
    charger_table,
    dossier_table,
    echantillonner_points,
    lisser_normales,
    mesures_pose,
    normer,
    plus_proche_gt,
    racine,
    rassembler,
    visibles,
)

HORS_REFLET = 20.0  # degrés entre la normale et la bissectrice au-delà desquels on juge le modèle mat
QUANTILES = [10, 25, 50, 75, 90]


def accord_mat(t, hors_reflet=HORS_REFLET, mini=10):
    """Par point, ajustement de rvb_E = couleur × n·l sur les mesures valides : résidu relatif, corrélation, effectif."""
    ok = np.asarray(t["drapeaux"]) == 0
    if hors_reflet:
        ok &= np.asarray(t["nh"]) < np.cos(np.radians(hors_reflet))
    n_points = len(t["debut"]) - 1
    point = np.broadcast_to(np.asarray(t["obs_point"])[:, None], ok.shape)[ok]
    nl = np.asarray(t["nl"])[ok].astype(float)
    m = np.asarray(t["rvb_E"])[ok].astype(float)

    def somme(x):
        return np.bincount(point, x, n_points)

    n = somme(np.ones_like(nl))
    snn = somme(nl * nl)
    smm = sum(somme(m[:, c] ** 2) for c in range(3))
    explique = sum(somme(m[:, c] * nl) ** 2 for c in range(3))
    g = m.mean(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        residu = np.sqrt(np.clip(smm - explique / snn, 0, None) / smm)
        cov = n * somme(g * nl) - somme(g) * somme(nl)
        correlation = cov / np.sqrt((n * somme(g * g) - somme(g) ** 2) * (n * snn - somme(nl) ** 2))
    garde = n >= mini
    return np.where(garde, residu, np.nan), np.where(garde, correlation, np.nan), n


def erreur_normale(t, normales, mini=6, bloc=200_000):
    """Par observation (point, pose) : angle entre la normale du maillage et celle de la stéréophotométrie mate."""
    angles = np.full(len(t["obs_point"]), np.nan)
    for i in range(0, len(angles), bloc):
        s = np.s_[i : i + bloc]
        ok = (np.asarray(t["drapeaux"][s]) == 0).astype(float)
        l = np.asarray(t["l"][s], float)
        gris = np.asarray(t["rvb_E"][s], float).mean(-1)
        A = np.einsum("nk,nki,nkj->nij", ok, l, l)
        b = np.einsum("nk,nki,nk->ni", ok, l, gris)
        garde = ok.sum(1) >= mini
        A[~garde] = np.eye(3)
        A += 1e-9 * np.trace(A, axis1=1, axis2=2)[:, None, None] * np.eye(3)
        n_ps = normer(np.linalg.solve(A, b[..., None])[..., 0] + 1e-30)
        cosinus = (n_ps * normales[np.asarray(t["obs_point"][s])]).sum(1)
        angles[s] = np.where(garde, np.degrees(np.arccos(np.clip(cosinus, -1, 1))), np.nan)
    return angles


def niveau_images_noires(t):
    """Médiane de la valeur lue sous une LED à écarter, rapportée à la médiane du signal valide."""
    drapeaux = np.asarray(t["drapeaux"])
    gris = np.asarray(t["rvb"]).mean(-1)
    noires = (drapeaux & LED_EXCLUE) > 0
    if not noires.any():
        return None
    return float(np.median(gris[noires]) / np.median(gris[drapeaux == 0]))


def rapport_au_modele_mat(t, nl_mini=0.3):
    """Mesure rapportée à la prédiction mate du point, hors ombre et dans l'ombre portée prédite. Attendu : 1 et 0."""
    drapeaux, nl = np.asarray(t["drapeaux"]), np.asarray(t["nl"], float)
    gris = np.asarray(t["rvb_E"], float).mean(-1)
    point = np.broadcast_to(np.asarray(t["obs_point"])[:, None], nl.shape)
    ok, n_points = drapeaux == 0, len(t["debut"]) - 1
    couleur = np.bincount(point[ok], (gris * nl)[ok], n_points) / np.maximum(np.bincount(point[ok], (nl * nl)[ok], n_points), 1e-12)
    rapport = gris / np.maximum(couleur[point] * nl, 1e-12)
    eclaire = nl > nl_mini
    return {
        "hors_ombre": np.percentile(rapport[ok & eclaire], QUANTILES).round(3).tolist(),
        "ombre_portee": np.percentile(rapport[(drapeaux == OMBRE) & eclaire], QUANTILES).round(3).tolist(),
    }


def resume(residu, correlation, selection=None):
    if selection is not None:
        residu, correlation = residu[selection], correlation[selection]
    fini = np.isfinite(residu)
    if not fini.any():
        return {"points": 0}
    return {
        "points": int(fini.sum()),
        "residu_quantiles": np.percentile(residu[fini], QUANTILES).round(4).tolist(),
        "correlation_quantiles": np.nanpercentile(correlation[fini], QUANTILES).round(4).tolist(),
    }


def contre_epreuves(objet, tier, n_points=5000, poses=range(0, 84, 7), graine=1, rayon_normale=0.25):
    """La même mesure d'accord avec une convention fausse à la fois. La bonne doit gagner."""
    base = charger_scene(objet, tier)
    points, normales, n_geo = echantillonner_points(base, n_points, graine, rayon_normale)
    variantes = {
        "reference": ({}, {}),
        "sans retournement W": ({"retournement_w": False}, {}),
        "LED decalees de +1 dans l'anneau": ({"decalage_led": 1}, {}),
        "LED decalees de -1 dans l'anneau": ({"decalage_led": -1}, {}),
        "modele de LED isotrope": ({"modele_led": "isotropic"}, {}),
        "sans soustraire l'image noire": ({}, {"soustraire_noir": False}),
    }
    resultats = {}
    for nom, (options_scene, options_mesure) in variantes.items():
        scene = charger_scene(objet, tier, base=base, **options_scene)
        t = rassembler(scene, points, normales, n_geo, poses, **options_mesure)
        r = resume(*accord_mat(t)[:2])
        r["tout_valide"] = resume(*accord_mat(t, hors_reflet=0)[:2])
        candidats = sum(visibles(scene, k, points, normales, n_geo, dans_masque=False)[0].sum() for k in poses)
        r["part_dans_masque"] = round(float(len(t["obs_point"]) / max(candidats, 1)), 4)
        r["erreur_normale_quantiles_deg"] = np.nanpercentile(erreur_normale(t, normales), QUANTILES).round(2).tolist()
        r["niveau_images_noires"] = niveau_images_noires(t)
        if nom == "reference":
            E_reference = t["E"]
        elif t["E"].shape == E_reference.shape:
            rapport = t["E"] / E_reference
            r["E_sur_E_reference"] = {"moyenne": round(float(rapport.mean()), 4), "dispersion": round(float(rapport.std() / rapport.mean()), 4)}
        resultats[nom] = r
        print(nom, r, flush=True)
    return resultats


def points_des_pixels(scene, k, rayon_normale=0.25):
    """Point de surface vu par chaque pixel du masque de la pose k, avec sa normale lissée et celle de sa face."""
    ys, xs = np.nonzero(scene.masque(k))
    directions = normer(np.stack([(xs - scene.cx) / scene.f, (ys - scene.cy) / scene.f, np.ones(len(xs))], 1) @ scene.R[k].T)
    points, _, faces = scene.rayons.intersects_location(np.tile(scene.C[k], (len(xs), 1)), directions, multiple_hits=False)
    n_geo = np.asarray(scene.maillage.face_normals[faces])
    return points, lisser_normales(scene, points, n_geo, rayon_normale), n_geo


def rendu_mat(scene, k, leds, rayon_normale=0.25):
    """Pour chaque LED : image réelle et image prédite par le modèle mat, couleur ajustée sur les 29 autres LED."""
    points, normales, n_geo = points_des_pixels(scene, k, rayon_normale)
    tranches = [np.s_[i : i + 100_000] for i in range(0, len(points), 100_000)]
    blocs = [mesures_pose(scene, k, points[t], normales[t], n_geo[t])[1] for t in tranches]
    m = {nom: np.concatenate([bloc[nom] for bloc in blocs]) for nom in ("obs_pixel", "E", "nl", "rvb", "drapeaux")}
    x, y = np.rint(m["obs_pixel"]).astype(int).T
    cadre = np.s_[y.min() : y.max() + 1, x.min() : x.max() + 1]
    eclaire = m["E"] * np.clip(m["nl"], 0, None) * ((m["drapeaux"] & OMBRE) == 0)
    poids = eclaire * (m["drapeaux"] == 0)
    paires = []
    for led in leds:
        autres = np.arange(N_LED) != led
        couleur = (m["rvb"][:, autres] * poids[:, autres, None]).sum(1) / np.maximum((poids[:, autres] ** 2).sum(1), 1e-12)[:, None]
        reel = np.zeros((scene.hauteur, scene.largeur, 3))
        predit = np.zeros_like(reel)
        reel[y, x] = m["rvb"][:, led]
        predit[y, x] = couleur * eclaire[:, led, None]
        ecart = np.sqrt(((reel - predit) ** 2).sum() / (reel**2).sum())
        paires.append((reel[cadre], predit[cadre], float(ecart)))
    return paires


def planche(scene, poses, leds, chemin, rayon_normale=0.25):
    fig, axes = plt.subplots(len(poses), 2 * len(leds), figsize=(3.2 * 2 * len(leds), 3.2 * len(poses)), squeeze=False)
    ecarts = {}
    for ligne, k in enumerate(poses):
        for j, (reel, predit, ecart) in enumerate(rendu_mat(scene, k, leds, rayon_normale)):
            gain = np.percentile(reel[reel.sum(-1) > 0], 99.5)
            ecarts[f"pose {k} LED {leds[j]}"] = round(ecart, 4)
            titres = (f"pose {k}, LED {leds[j]} : réelle", f"prédite (mat), écart {ecart:.2f}")
            for ax, image, titre in zip(axes[ligne, 2 * j : 2 * j + 2], (reel, predit), titres):
                ax.imshow(np.clip(image / gain, 0, 1) ** (1 / 2.2))
                ax.set_title(titre, fontsize=9)
                ax.axis("off")
    fig.tight_layout()
    fig.savefig(chemin, dpi=130)
    plt.close(fig)
    return ecarts


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--objet", default="lego")
    ap.add_argument("--tier", default="d8")
    ap.add_argument("--points", type=int, default=50000, help="taille de la table déjà construite")
    ap.add_argument("--sortie", type=Path, default=Path("runs/E007_dome"))
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)

    t = charger_table(dossier_table(a.objet, a.tier, a.points))
    n_points = len(t["points"])
    vues = np.diff(t["debut"])
    proche = plus_proche_gt(a.objet, np.asarray(t["points"]))
    vues_martine = np.load(racine() / "martine" / a.objet / "gt" / "attributes" / "visibility_count.npy")[proche]
    bilan = {
        "table": {
            "points": n_points,
            "observations": int(len(t["obs_point"])),
            "vues_par_point_mediane": float(np.median(vues)),
            "vues_par_point_mediane_martine": float(np.median(vues_martine)),
            "points_jamais_vus": float((vues == 0).mean()),
            "correlation_avec_le_compte_de_martine": float(np.corrcoef(vues, vues_martine)[0, 1]),
        }
    }
    print(bilan["table"], flush=True)

    zones = {"tous les points": np.ones(n_points, bool)}
    zones |= {f"zone {nom}": np.asarray(t[f"masque_{nom}"]) for nom in t["meta"]["masques"]}
    zones["hors de toute zone"] = ~np.any([z for nom, z in zones.items() if nom != "tous les points"] or [zones["tous les points"]], axis=0)
    bilan["part_des_points"] = {zone: float(sel.mean()) for zone, sel in zones.items()}
    bilan["accord_mat"] = {}
    for nom, hors_reflet in (("hors reflet", HORS_REFLET), ("tout valide", 0)):
        residu, correlation, _ = accord_mat(t, hors_reflet)
        bilan["accord_mat"][nom] = {zone: resume(residu, correlation, sel) for zone, sel in zones.items()}
        print(nom, bilan["accord_mat"][nom], flush=True)
    angles = erreur_normale(t, np.asarray(t["normales"], float))
    obs_point = np.asarray(t["obs_point"])
    bilan["erreur_normale_quantiles_deg"] = {
        zone: np.nanpercentile(angles[sel[obs_point]], QUANTILES).round(2).tolist() for zone, sel in zones.items()
    }
    bilan["rapport_au_modele_mat"] = rapport_au_modele_mat(t)
    print(bilan["erreur_normale_quantiles_deg"], bilan["rapport_au_modele_mat"], flush=True)

    rayon = t["meta"]["rayon_normale_mm"]
    bilan["contre_epreuves"] = contre_epreuves(a.objet, a.tier, rayon_normale=rayon)
    bilan["planche"] = planche(charger_scene(a.objet, a.tier), [5, 33, 60], [2, 14, 27], a.sortie / "planche_mat.png", rayon)
    (a.sortie / "verification.json").write_text(json.dumps(bilan, indent=1, ensure_ascii=False), encoding="utf-8")
    print(a.sortie / "verification.json")
