"""E026 : toutes les méthodes de la branche sur les mêmes mesures du banc de synthèse rendu sur le cluster.

Le banc `synthetic-cluster` est au format de MARTINE (`mvps/d8`, `gt/`, calibration). On le lit avec `charger_scene`
en changeant seulement la racine, comme une méthode lirait MARTINE. Ce qui manque est téléchargé depuis le dépôt
Hugging Face du projet (`matseg.sources`), publié depuis cette même copie. La table des mesures est construite en mémoire
(la place manque sur le disque), complétée par les ombres du plateau, puis chaque méthode reçoit les mêmes mesures.

Seul `noter` lit `verite/` : les faces des points pour la matière, `couleur_pcd.npy` pour la couleur. La géométrie du
plateau (centre, axe, rayon) est lue dans `verite/scene.json` : c'est le dispositif, pas la matière, et sur MARTINE
elle se déduit des poses et du point le plus bas du maillage (`docs/banc-synthese.md`).

    uv run python -m matseg.banc_cluster s01_sphere_coupee        # une scène, toutes les méthodes
    uv run python -m matseg.banc_cluster --bilan                  # tableau et figures à partir des sorties
"""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np
import trimesh
from scipy.cluster.vq import kmeans2
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree

from matseg import ajustement as aj
from matseg import descente, groupes, pics, pics_angles
from matseg.diffus import charger
from matseg.echelle import ECHELLE_RVB
from matseg.mesures import OMBRE, charger_scene, lisser_normales, racine, rassembler
from matseg.sources import BANC, assurer, provenance

JEU = BANC
SORTIE = Path("runs/E026")
SCENES = ("s00_sphere_mate", "s00_sphere_brillante", "s00_ensemble", "s01_sphere_coupee", "s02a_tache_3",
          "s02b_tache_10", "s02c_bande", "s03_croisement", "s04_facettes", "s05_rock", "s06a_reflets",
          "s06b_rugosite_variable", "s07_bol")
ENSEMBLE = ("s00_sphere_mate", "s00_sphere_brillante")
POINTS = 20000
POINTS_E019 = 6000  # densité native des variantes de la branche distante (E023, E024)
COLONNES = ("debut", "obs_point", "obs_pose", "l", "rvb_E", "drapeaux", "nh", "angle_lh")
# (nom, densité). Les variantes distantes et E016 tournent aussi à l'autre densité, pour séparer méthode et densité.
METHODES = (("couleur", POINTS), ("e016", POINTS), ("e016", POINTS_E019), ("e018", POINTS), ("e020_modes", POINTS),
            ("e020_melange", POINTS), ("e023_pics_locaux", POINTS_E019), ("e024_pics_verifies", POINTS_E019),
            ("e023_pics_locaux", POINTS), ("e024_pics_verifies", POINTS), ("e027_lobes", POINTS_E019), ("e030_placebo", POINTS_E019), ("e031_regions", POINTS_E019), ("e033_lobes", POINTS_E019), ("e033_regions", POINTS_E019), ("e034_lobes", POINTS_E019), ("e034_regions", POINTS_E019), ("e035_lobes", POINTS_E019), ("e035_regions", POINTS_E019),
            ("e037_angles", POINTS_E019))


def ombres_plateau(scene, t, points, plateau):
    """Mesures dont le segment point-LED traverse le disque du plateau, absent du maillage donné."""
    axe, centre = np.asarray(plateau["axe"]), np.asarray(plateau["centre"])
    for k in np.unique(t["obs_pose"]):
        lignes = np.flatnonzero(t["obs_pose"] == k)
        p = points[t["obs_point"][lignes]]
        sources = scene.C[k] + scene.led_pos @ scene.R[k].T
        h, fin = (p - centre) @ axe, (sources - centre) @ axe
        i, j = np.nonzero(h[:, None] * fin[None] < 0)
        if len(i) == 0:
            continue
        direction = sources[j] - p[i]
        s = -h[i] / (direction @ axe)
        dedans = np.linalg.norm(p[i] - centre + s[:, None] * direction, axis=1) <= plateau["rayon"]
        t["drapeaux"][lignes[i[dedans]], j[dedans]] |= OMBRE


def dossier_cache(nom, n_points=POINTS):
    return racine() / "derived" / "mesures" / JEU / f"{nom}_d8_{n_points}"


def table(nom, n_points=POINTS, graine=0):
    """Table de `construire` gardée sur le disque (0,7 Go par scène), ouverte sans être chargée en mémoire."""
    dossier = dossier_cache(nom, n_points)
    if not (dossier / "info.json").exists():
        t, info = construire(nom, n_points, graine)
        dossier.mkdir(parents=True, exist_ok=True)
        for c, v in t.items():
            np.save(dossier / f"{c}.npy", v)
        (dossier / "info.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    t = {c.stem: np.load(c, mmap_mode="r") for c in dossier.glob("*.npy")}
    return t, json.loads((dossier / "info.json").read_text(encoding="utf-8"))


def construire(nom, n_points=POINTS, graine=0):
    """Table des mesures d'une scène du banc, en mémoire, et faces des points tirés (pour la notation seule)."""
    scene = charger_scene(nom, "d8", jeu=JEU)
    assurer(JEU, nom, "d8", verite=True)
    points, faces = trimesh.sample.sample_surface(scene.maillage, n_points, seed=graine)[:2]
    points = np.asarray(points)
    n_geo = np.asarray(scene.maillage.face_normals[faces])
    normales = lisser_normales(scene, points, n_geo, 0.25)
    complet = rassembler(scene, points, normales, n_geo)
    t = {c: complet[c] for c in COLONNES}
    plateau = json.loads((racine() / JEU / nom / "verite" / "scene.json").read_text(encoding="utf-8"))["plateau"]
    hauteur = (points - plateau["centre"]) @ np.asarray(plateau["axe"])
    avant = int((t["drapeaux"] == 0).sum())
    ombres_plateau(scene, t, points, plateau)
    t.update(points=points, normales=normales, faces=np.asarray(faces))
    info = {"hauteur_mini_mm": round(float(hauteur.min()), 3), "mesures_valides": int((t["drapeaux"] == 0).sum()),
            "ombres_plateau": avant - int((t["drapeaux"] == 0).sum()), "lignes": int(len(t["obs_point"]))}
    return t, info


def donnees(tables, n_points):
    """Comme `etape_c.charger_noms` : un tirage de points par table, les objets décalés de 10 m les uns des autres."""
    ds, tous, normales, vus, faces = [], [], [], [], []
    decalage = 0
    for j, t in enumerate(tables):
        d = charger(t, n_points)
        tires = np.sort(np.random.default_rng(0).choice(len(t["debut"]) - 1, min(n_points, len(t["debut"]) - 1), replace=False))
        d["i"] = d["i"] + decalage
        d["local"] = np.searchsorted(tires, d["obs_point"]) + sum(len(x) for x in tous)
        vus.append(np.isin(tires, np.unique(d["obs_point"])))
        d["obs_point"] = d["obs_point"] + j * 10**7
        decalage += len(d["n0"])
        ds.append(d)
        tous.append(t["points"][tires] + [j * 1e4, 0, 0])
        normales.append(t["normales"][tires])
        faces.append(t["faces"][tires])
    d = {c: np.concatenate([x[c] for x in ds]) for c in ds[0]}
    return d, np.concatenate(tous), np.concatenate(normales), np.concatenate(vus), faces


def vers_e019(d, tous, normales, vus):
    """Les mêmes mesures au format des variantes distantes (`banc_exr`) : réflectance absolue, une ligne par vue."""
    return {"point": d["local"], "pose": d["obs_pose"], "m": (d["m"] * ECHELLE_RVB).astype(np.float32), "l": d["l"],
            "v": d["v"], "lv": d["lv"], "drapeaux": d["drapeaux"], "ok": d["ok"], "p": tous, "n": normales,
            "n0": d["n0"], "vus": vus, "i": d["i"]}


def albedo_rvb(d, m):
    """Amplitude de Lambert par point et par canal, sur les mesures loin du reflet. Sert seulement à la référence."""
    n0 = d["n0"][d["i"]].astype(np.float32)
    h = d["l"] + d["v"][:, None].astype(np.float32)
    h /= np.linalg.norm(h, axis=-1, keepdims=True)
    loin = np.einsum("nki,ni->nk", h, n0) < np.cos(np.radians(pics.LOIN))
    p = np.clip(np.einsum("nki,ni->nk", d["l"], n0), 0, None)
    ok = (d["drapeaux"] == 0) & loin & (p > 0.1)
    point = np.broadcast_to(d["i"][:, None], p.shape)[ok]
    pp = np.maximum(np.bincount(point, (p * p)[ok], len(d["n0"])), 1e-30)
    return np.stack([np.bincount(point, (m[..., c] * p)[ok], len(d["n0"])) / pp for c in range(3)], 1)


def predire(methode, d, tous, normales, vus, k_vrai):
    """Étiquette de chaque point de `tous`. Seule la référence `couleur` reçoit le vrai nombre de matériaux."""
    m = (d["m"] * ECHELLE_RVB).astype(np.float32)
    info = {}
    if methode == "couleur":
        a = albedo_rvb(d, m)
        _, e = kmeans2(a, k_vrai, minit="++", seed=0) if k_vrai > 1 else (None, np.zeros(len(a), int))
        z = np.zeros(len(tous), int)
        z[vus] = e
        z[~vus] = e[cKDTree(tous[vus]).query(tous[~vus])[1]] if (~vus).any() else z[~vus]
        return z, info
    if methode == "e016":
        from matseg.chaine import segmenter_revisee
        r = segmenter_revisee(d, m, tous, vus, device="cpu")
        return r.pop("etiquettes"), {"materiaux": r["materiaux"], "retraits": r["retraits"]}
    if methode == "e027_lobes":
        from matseg import lobes
        r = lobes.segmenter(vers_e019(d, tous, normales, vus))
        return r.pop("etiquettes"), {c: v for c, v in r.items() if not c.startswith("_") and c != "k"}
    if methode in ("e033_lobes", "e033_regions", "e034_lobes", "e034_regions", "e035_lobes", "e035_regions"):
        from matseg import invariant
        f = {"e033_lobes": invariant.segmenter_lobes, "e033_regions": invariant.segmenter_regions,
             "e034_lobes": invariant.segmenter_lobes_e034, "e034_regions": invariant.segmenter_regions_e034,
             "e035_lobes": invariant.segmenter_lobes_e035, "e035_regions": invariant.segmenter_regions_e035}[methode]
        r = f(vers_e019(d, tous, normales, vus))
        return r.pop("etiquettes"), {c: v for c, v in r.items() if not c.startswith("_") and c != "k"}
    if methode in ("e030_placebo", "e031_regions"):
        from matseg import placebo
        f = placebo.segmenter if methode == "e030_placebo" else placebo.segmenter_regions
        r = f(vers_e019(d, tous, normales, vus))
        return r.pop("etiquettes"), {c: v for c, v in r.items() if not c.startswith("_") and c != "k"}
    if methode.startswith("e02") and methode[3] in "34":
        from matseg import pics_locaux, pics_verifies
        r = (pics_locaux if methode[3] == "3" else pics_verifies).segmenter(vers_e019(d, tous, normales, vus))
        return r.pop("etiquettes"), {c: v for c, v in r.items() if c != "k"}
    if methode.startswith("e044_"):
        from matseg import contours
        if methode not in contours.METHODES:
            raise ValueError(f"Variante E044 inconnue : {methode}")
        lumiere = contours.mesurer(d, m, tous, vus, normales)
        for nom, z, statut in contours.variantes(lumiere, tous, normales):
            if nom == methode:
                return z, {"statut": statut, "points_surs": int(lumiere.sur.sum())}
    if methode in ("e042_ps", "e042_ps_brut"):
        from matseg import pics_adaptatifs
        return pics_adaptatifs.segmenter(d, m, tous, vus, normales, corriger=methode == "e042_ps")
    if methode == "e043_combine":
        from matseg import pics_adaptatifs
        return pics_adaptatifs.segmenter_combine(d, m, tous, vus, normales)
    if methode == "e042_hybride":
        from matseg import pics_adaptatifs
        return pics_adaptatifs.segmenter_hybride(d, m, tous, vus, normales)
    if methode == "e037_angles" or methode in pics_angles.ABLATIONS:
        return pics_angles.segmenter(d, m, tous, vus, **pics_angles.ABLATIONS.get(methode, {}))
    s = pics.mesurer(d, m)
    if methode == "e018":
        e, detail = pics.etiqueter(s, tous, vus)
        return e, {"taux_temoin": detail["taux_temoin"], "morceaux_avec_avis": int((detail["reflet"][1] >= pics.MESURES_MINI).sum())}
    c = descente.compter(s, len(d["n0"]))
    R, K = np.zeros(len(tous)), np.zeros(len(tous))
    R[vus], K[vus] = c["R"], c["K"]
    plancher = max(pics.TAUX_PLANCHER, float(c["Kt"].sum() / max(c["Rt"].sum(), 1)))
    f = descente.fenetres(tous, vus, c)
    taux = groupes.modes(f, R, K, plancher) if methode == "e020_modes" else groupes.melange(R, K, plancher)
    e = np.unique(descente.par_fenetre(tous, vus, c, taux, f), return_inverse=True)[1]
    return e, {"taux_des_groupes": np.round(taux, 5).tolist(), "plancher": round(plancher, 6)}


def verite(noms, faces, tables):
    """Matière (0 à K-1, numérotée à la suite d'une scène à l'autre) et couleur de base de chaque point tiré."""
    y, couleur, decalage = [], [], 0
    for nom, f, t in zip(noms, faces, tables):
        assurer(JEU, nom, "d8", verite=True)
        dossier = racine() / JEU / nom / "verite"
        nuage = np.load(racine() / JEU / nom / "gt" / "gt_pcd.npy")
        tires = np.sort(np.random.default_rng(0).choice(len(t["debut"]) - 1, len(f), replace=False))
        proche = cKDTree(nuage).query(t["points"][tires], workers=-1)[1]
        if (dossier / "degradation.json").exists():
            # Maillage donné dégradé (piège 8) : ses faces ne sont pas celles de la vérité, on passe par le nuage.
            mat = np.load(dossier / "materiau_pcd.npy")[proche].astype(int) - 1
        else:
            mat = np.load(dossier / "materiau_faces.npy").ravel()[f].astype(int) - 1
        y.append(mat + decalage)
        decalage += mat.max() + 1
        couleur.append(np.load(dossier / "couleur_pcd.npy")[proche].astype(np.float32))
    couleur = np.concatenate(couleur)
    _, id_couleur = np.unique(couleur.round(3), axis=0, return_inverse=True)
    return np.concatenate(y), id_couleur.ravel()


def scores(y, z, vus, id_couleur):
    """K, ARI, mIoU après appariement hongrois (zéro pour une matière sans groupe), ARI contre la couleur."""
    n = max(z.max(), y.max()) + 1
    t = np.zeros((n, n), int)
    np.add.at(t, (y, z), 1)
    iou = t / np.maximum(t.sum(1)[:, None] + t.sum(0)[None] - t, 1)
    _, j = linear_sum_assignment(-iou)
    k_vrai = int(y.max()) + 1
    r = {"k": int(len(np.unique(z))), "k_vrai": k_vrai, "ari": round(aj.ari(y, z), 4), "ari_vus": round(aj.ari(y[vus], z[vus]), 4),
         "miou": round(float(iou[np.arange(k_vrai), j[:k_vrai]].mean()), 4),
         "iou_par_matiere": [round(float(iou[a, j[a]]), 4) for a in range(k_vrai)],
         "part_du_plus_grand_groupe": round(float(np.bincount(z).max() / len(z)), 4)}
    if 1 < id_couleur.max() + 1 <= 10:
        r["ari_contre_couleur"] = round(aj.ari(id_couleur, z), 4)
    return r


def lancer(nom, methodes=METHODES):
    """Prédit et note les méthodes demandées. Les résultats déjà présents dans `scores.json` sont gardés."""
    dossier = SORTIE / nom
    dossier.mkdir(parents=True, exist_ok=True)
    ancien = json.loads((dossier / "scores.json").read_text(encoding="utf-8"))["resultats"] if (dossier / "scores.json").exists() else {}
    noms = ENSEMBLE if nom == "s00_ensemble" else (nom,)
    debut = perf_counter()
    tables, infos = zip(*[table(x) for x in noms])
    preparation = {"secondes_table": round(perf_counter() - debut, 1), "tables": dict(zip(noms, infos))}
    print(nom, preparation, flush=True)
    resultats = dict(ancien)
    for n_points in sorted({n for _, n in methodes}):
        d, tous, normales, vus, faces = donnees(tables, n_points)
        y, id_couleur = verite(noms, faces, tables)
        np.savez(dossier / f"verite_{n_points}.npz", y=y, couleur=id_couleur, vus=vus, tous=tous)
        for methode, n in methodes:
            if n != n_points:
                continue
            cle = f"{methode}_{n_points}"
            debut = perf_counter()
            z, info = predire(methode, d, tous, normales, vus, int(y.max()) + 1)
            secondes = round(perf_counter() - debut, 1)
            z = np.unique(z, return_inverse=True)[1].ravel()
            np.save(dossier / f"{cle}.npy", z)
            resultats[cle] = {**scores(y, z, vus, id_couleur), "secondes": secondes, "points": int(len(tous)),
                              "part_vus": round(float(vus.mean()), 4), "info": info}
            print(nom, cle, {c: v for c, v in resultats[cle].items() if c != "info"}, flush=True)
    sortie = {"scene": nom, **preparation, "donnees": provenance(JEU, noms), "resultats": resultats}
    (dossier / "scores.json").write_text(json.dumps(sortie, indent=1, ensure_ascii=False, default=float), encoding="utf-8")


def bilan(sortie=SORTIE):
    """Tableau scène × méthode (K, ARI, mIoU), moyennes, CSV, Markdown et figure. Lit seulement les `scores.json`."""
    import csv

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    presentes = sorted(p.parent.name for p in sortie.glob("*/scores.json"))
    lignes, scenes = [], [s for s in SCENES if s in presentes] + [s for s in presentes if s not in SCENES]
    res = {s: json.loads((sortie / s / "scores.json").read_text(encoding="utf-8"))["resultats"] for s in scenes}
    methodes = sorted({m for r in res.values() for m in r}, key=lambda m: (m.rsplit("_", 1)[0], int(m.rsplit("_", 1)[1])))
    for s in scenes:
        for m in methodes:
            if m in res[s]:
                r = res[s][m]
                lignes.append([s, m, r["k_vrai"], r["k"], r["ari"], r["miou"], r.get("ari_contre_couleur"), r["secondes"]])
    with (sortie / "comparaison.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["scene", "methode", "k_vrai", "k", "ari", "miou", "ari_contre_couleur", "secondes"])
        w.writerows(lignes)
    miou = np.array([[res[s].get(m, {}).get("miou", np.nan) for m in methodes] for s in scenes])
    kjuste = np.array([[float(res[s][m]["k"] == res[s][m]["k_vrai"]) if m in res[s] else np.nan for m in methodes] for s in scenes])
    md = ["| Scène | " + " | ".join(methodes) + " |", "|---|" + "---|" * len(methodes)]
    for i, s in enumerate(scenes):
        md.append(f"| `{s}` | " + " | ".join("" if np.isnan(miou[i, j]) else f"{miou[i, j]:.2f} ({res[s][methodes[j]]['k']}/{res[s][methodes[j]]['k_vrai']})" for j in range(len(methodes))) + " |")
    md.append("| moyenne mIoU | " + " | ".join(f"{np.nanmean(miou[:, j]):.3f}" for j in range(len(methodes))) + " |")
    md.append("| K juste | " + " | ".join(f"{int(np.nansum(kjuste[:, j]))}/{int(np.sum(~np.isnan(kjuste[:, j])))}" for j in range(len(methodes))) + " |")
    (sortie / "comparaison.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    fig, ax = plt.subplots(figsize=(1.0 * len(methodes) + 3, 0.45 * len(scenes) + 2))
    im = ax.imshow(miou, vmin=0, vmax=1, cmap="viridis", aspect="auto")
    for i in range(len(scenes)):
        for j in range(len(methodes)):
            if not np.isnan(miou[i, j]):
                ax.text(j, i, f"{miou[i, j]:.2f}\n{res[scenes[i]][methodes[j]]['k']}/{res[scenes[i]][methodes[j]]['k_vrai']}", ha="center", va="center", fontsize=7, color="white" if miou[i, j] < 0.6 else "black")
    ax.set_xticks(range(len(methodes)), methodes, rotation=40, ha="right", fontsize=8)
    ax.set_yticks(range(len(scenes)), scenes, fontsize=8)
    ax.set_title(f"{sortie.name}, banc {JEU} : mIoU et K trouvé / K vrai", loc="left", fontsize=10)
    fig.colorbar(im, ax=ax, fraction=0.03)
    fig.tight_layout()
    fig.savefig(sortie / "comparaison.png", dpi=130)
    print("\n".join(md))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scenes", nargs="*")
    ap.add_argument("--bilan", action="store_true")
    ap.add_argument("--jeu", default=JEU, help="synthetic pour les variantes à géométrie dégradée (s08), rendues en "
                    "local et absentes du dépôt")
    ap.add_argument("--methodes", nargs="+", help="noms_densité, par exemple e016_20000 ; toutes par défaut")
    ap.add_argument("--sortie", type=Path, help="dossier d'un nouvel essai (E042), à la place de runs/E026")
    a = ap.parse_args()
    JEU, SORTIE = a.jeu, SORTIE if a.jeu == JEU else Path(f"runs/E028_{a.jeu}")
    SORTIE = a.sortie or SORTIE
    choix = METHODES if not a.methodes else tuple((m.rsplit("_", 1)[0], int(m.rsplit("_", 1)[1])) for m in a.methodes)
    for nom in a.scenes:
        lancer(nom, choix)
    if a.bilan:
        bilan(SORTIE)
