"""Étape C : la segmentation complète sur de vraies images de MARTINE.

Par défaut, la chaîne révisée d'E016 (`chaine.segmenter_revisee`) : coûts robustes à couleur éliminée, normale affinée
par matériau, nombre de matériaux et étiquettes par une seule énergie. Les mesures sont mises en réflectance absolue
par `ECHELLE_RVB` (`matseg.echelle`, E013). `--chaine origine` rejoue la chaîne d'E011 à E014, avec `--echelle`.
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from matseg import chaine
from matseg.diffus import charger
from matseg.echelle import ECHELLE, ECHELLE_RVB
from matseg.mesures import charger_table, dossier_table, lire_exr, racine
from matseg.spheres import _vue, dossier_table_sphere
from matseg.tous_les_points import tirage

SERIE = np.array(["#257de0", "#f47230", "#00b894", "#c94fd6", "#e8b100", "#6b6b6b"])


def table(nom):
    if nom.startswith("sphere_"):
        return dossier_table_sphere(nom.split("_")[1], 20000)
    objet, tier = nom.rsplit("_", 1)
    return dossier_table(objet, tier, 50000)


def fusionner(ds):
    """Plusieurs tables chargées en une seule scène : les indices de points se suivent."""
    sortie, decalage = {}, 0
    for d in ds:
        d = {**d, "i": d["i"] + decalage}
        decalage += len(d["n0"])
        for c, v in d.items():
            sortie.setdefault(c, []).append(v)
    return {c: np.concatenate(v) for c, v in sortie.items()}


def charger_noms(noms, n_points):
    ds, tous, vus, poses = [], [], [], []
    for j, nom in enumerate(noms):
        t = charger_table(table(nom))
        d = charger(t, n_points)
        tires = tirage(t, n_points)
        d["obs_point"] = d["obs_point"] + j * 10**7
        ds.append(d)
        tous.append(np.asarray(t["points"])[tires].astype(float) + j * 1e4)
        vus.append(np.isin(tires, np.unique(np.asarray(d["obs_point"]) - j * 10**7)))
        poses.append((t, tires))
    return fusionner(ds), np.concatenate(tous), np.concatenate(vus), poses


def segmenter(d, tous, vus, echelle, metaux=True):
    r = chaine.segmenter(d, d["m"] * echelle, tous, vus, metaux)
    etiquettes = r.pop("par_lam")[chaine.LAM]
    r.pop("brut")
    r.pop("normales_valeurs")
    r["points"], r["part_vus"] = int(len(tous)), round(float(vus.mean()), 4)
    r["effectifs"] = np.bincount(etiquettes, minlength=r["k"]).tolist()
    return etiquettes, r


MOKA_AXE, MOKA_CENTRE = np.array([-0.114, 0.863, 0.492]), np.array([6.726, -6.317, -7.341])
MOKA_SOUPAPE, MOKA_RAYON_SOUPAPE = np.array([-23.0, -49.0, -15.1]), 12.0  # mm


def annoter_moka(points):
    """Annotation géométrique approximative de `moka_pot` : 1 pour le plastique noir, 0 pour le métal, -1 sans avis.

    Faite par un agent le 2026-12-12 d'après la forme (E016), pas relue par le groupe. Plastique : la poignée (x sous
    -36 mm) et le bouton du couvercle (plus de 77 mm le long de l'axe du pot). Les jonctions sont laissées sans avis.
    La soupape de sécurité, dorée, sur le flanc de la base, est un troisième matériau (un autre métal, Q14) : elle
    est sans avis depuis le 2026-12-13, à la demande de xelema. Repérée par la couleur des points (E019) : points
    dorés jusqu'à 8,9 mm de son centre, 12 mm avec la marge.
    """
    h, x = (points - MOKA_CENTRE) @ MOKA_AXE, points[:, 0]
    doute = ((x >= -36) & (x < -28) & (h > 45)) | ((h > 73) & (h <= 77)) | (np.linalg.norm(points - MOKA_SOUPAPE, axis=1) < MOKA_RAYON_SOUPAPE)
    return np.where(doute, -1, ((x < -36) | (h > 77)).astype(int))


REFERENCES_MOKA = ("labels_3", "labels_2", "geometrique")
VERITE_MOKA = "labels_3"


def verite_moka(points, reference=None):
    """Vérité de `moka_pot` pour la notation : 0 aluminium, 1 plastique noir, 2 laiton, -1 sans avis.

    `labels_3`, par défaut depuis le 2026-12-15 (Q19) : les labels relus, publiés en version 1, en trois matières.
    `labels_2` : les mêmes, laiton sans avis, comme la soupape de l'annotation géométrique. `geometrique` :
    `annoter_moka`, pour rejouer les fiches E015 à E047. Sans `reference`, `VERITE_MOKA`, que l'option `--verite` des
    scripts fixe.
    """
    reference = reference or VERITE_MOKA
    if reference == "geometrique":
        return annoter_moka(points)
    from matseg.sources import labels_martine

    y, fiche = labels_martine("moka_pot", "d8", points)
    if y is None or [m["nom"] for m in fiche["materiaux"]] != ["aluminium", "plastique_noir", "laiton"]:
        raise ValueError("Labels relus de moka_pot absents ou inattendus")
    return np.where(y == 2, -1, y) if reference == "labels_2" else y


def option_verite(ap):
    ap.add_argument("--verite", choices=REFERENCES_MOKA, default=VERITE_MOKA,
                    help="vérité de moka_pot : labels relus en 3 matières (défaut), sans le laiton, ou annotation d'E015 à E047")


def choisir_verite(a):
    global VERITE_MOKA
    VERITE_MOKA = a.verite


def segmenter_revisee(d, tous, vus, metaux=True, device=None, normales_tous=None):
    """La chaîne révisée d'E016, avec l'échelle par canal (reflet d'un diélectrique gris)."""
    r = chaine.segmenter_revisee(d, (d["m"] * ECHELLE_RVB).astype(np.float32), tous, vus, metaux, device, normales_tous)
    etiquettes = r.pop("etiquettes")
    r["points"], r["part_vus"] = int(len(tous)), round(float(vus.mean()), 4)
    r["effectifs"] = np.bincount(etiquettes, minlength=r["k"]).tolist()
    return etiquettes, r


def image_pose(nom, t, k, led=None):
    """Somme des 30 images de la pose (ou une LED), pour l'affichage."""
    leds = range(30) if led is None else [led]
    if nom.startswith("sphere_"):
        z = _vue(nom.split("_")[1], k)
        return sum(z["images"][l].astype(np.float32) for l in leds), z["origine"]
    objet, tier = nom.rsplit("_", 1)
    dossier = racine() / "martine" / objet / "mvps" / tier / "images" / f"pose_{k:02d}"
    return sum(lire_exr(dossier / f"lighting_{l:02d}.exr") for l in leds), np.zeros(2, int)


def tracer(noms, poses, etiquettes, decoupes, chemin, n_vues=3):
    """Pour chaque objet, quelques poses : la photo, puis les matériaux trouvés posés sur les points visibles."""
    fig, axes = plt.subplots(len(noms), 2 * n_vues, figsize=(4 * n_vues * 2, 4 * len(noms)), squeeze=False)
    for r, (nom, (t, tires), lab) in enumerate(zip(noms, poses, decoupes)):
        obs_pose, obs_point = np.asarray(t["obs_pose"]), np.asarray(t["obs_point"])
        dans = np.isin(obs_point, tires)
        comptes = np.bincount(obs_pose[dans], minlength=int(obs_pose.max()) + 1)
        bonnes = np.flatnonzero(comptes >= 0.5 * comptes.max())
        for c, k in enumerate(bonnes[np.linspace(0, len(bonnes) - 1, n_vues).astype(int)]):
            lignes = np.flatnonzero(dans & (obs_pose == k))
            xy = np.asarray(t["obs_pixel"])[lignes]
            image, origine = image_pose(nom, t, int(k))
            xy_local = xy - origine
            x0, y0 = np.maximum(xy_local.min(0).astype(int) - 10, 0)
            x1, y1 = xy_local.max(0).astype(int) + 10
            photo = image[y0:y1, x0:x1]
            photo = np.clip(photo / np.percentile(photo, 99.5), 0, 1) ** (1 / 2.2)
            etiq = lab[np.searchsorted(tires, obs_point[lignes])]
            for a, avec in zip(axes[r, 2 * c : 2 * c + 2], (False, True)):
                a.imshow(photo)
                if avec:
                    a.scatter(xy_local[:, 0] - x0, xy_local[:, 1] - y0, c=SERIE[etiq % len(SERIE)], s=2, linewidths=0)
                a.set_title(f"{nom}, pose {k}" + (", matériaux" if avec else ""), loc="left", fontsize=9)
                a.axis("off")
    fig.tight_layout()
    fig.savefig(chemin, dpi=110)
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("noms", nargs="+", help="sphere_lambertian, sphere_specular, rock_d8, moka_pot_d8... segmentés ensemble")
    ap.add_argument("--points", type=int, default=20000)
    ap.add_argument("--echelle", type=float, default=ECHELLE, help="chaîne d'origine seulement : réflectance absolue par unité de rvb/E")
    ap.add_argument("--sans-metaux", action="store_true")
    ap.add_argument("--chaine", default="revisee", choices=["revisee", "origine"], help="revisee : E016, par défaut. origine : E013")
    ap.add_argument("--sortie", type=Path, help="par défaut runs/E016_reel, ou runs/E013_etape_c avec --chaine origine")
    option_verite(ap)
    a = ap.parse_args()
    choisir_verite(a)
    a.sortie = a.sortie or Path("runs/E016_reel" if a.chaine == "revisee" else "runs/E013_etape_c")
    a.sortie.mkdir(parents=True, exist_ok=True)
    d, tous, vus, poses = charger_noms(a.noms, a.points)
    if a.chaine == "origine":
        etiquettes, r = segmenter(d, tous, vus, a.echelle, not a.sans_metaux)
    else:
        etiquettes, r = segmenter_revisee(d, tous, vus, not a.sans_metaux)
    bornes = np.cumsum([0] + [len(p[1]) for p in poses])
    decoupes = [etiquettes[bornes[j] : bornes[j + 1]] for j in range(len(a.noms))]
    r["par_objet"] = {nom: np.bincount(e, minlength=r["k"]).tolist() for nom, e in zip(a.noms, decoupes)}
    if a.noms == ["moka_pot_d8"]:
        from matseg import ajustement as aj

        note = verite_moka(tous)
        r["verite_moka"] = VERITE_MOKA
        r["ari_verite"] = round(aj.ari(etiquettes[note >= 0], note[note >= 0]), 4)
        r["par_annotation"] = {nom: np.bincount(etiquettes[note == v], minlength=r["k"]).tolist() for v, nom in ((0, "metal"), (1, "plastique"), (2, "laiton"))}
    cle = "+".join(a.noms) + ("_sans_metaux" if a.sans_metaux else "")
    (a.sortie / f"{cle}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    np.save(a.sortie / f"{cle}_etiquettes.npy", etiquettes)
    tracer(a.noms, poses, etiquettes, decoupes, a.sortie / f"{cle}.png")
    print(json.dumps(r, ensure_ascii=False))
