"""Étape C : la segmentation complète sur de vraies images de MARTINE.

Chaîne : mesures par point, normales affinées, coûts à couleur éliminée (diélectriques et métaux), nombre de
matériaux, puis coupe de graphe sur tous les points (E011). Les mesures sont mises en réflectance absolue par
l'échelle `ECHELLE`, mesurée sur la boule de billard vernie (`matseg.echelle`).
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from matseg import ajustement as aj
from matseg.diffus import charger
from matseg.etape_b import K_MAX, MESURES_MINI, RETENU, modeles_mats
from matseg.mesures import charger_table, dossier_table, lire_exr, racine
from matseg.spheres import _vue, dossier_table_sphere
from matseg.tous_les_points import GAIN_MINI, LAM, VOISINS, tirage

SERIE = np.array(["#257de0", "#f47230", "#00b894", "#c94fd6", "#e8b100", "#6b6b6b"])


def table(nom):
    if nom.startswith("sphere_"):
        return dossier_table_sphere(nom.split("_")[1], 20000)
    objet, tier = nom.split("_")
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


def segmenter(d, tous, vus, echelle, metaux=True, lam=LAM):
    m = d["m"] * echelle
    ok = d["drapeaux"] == 0
    n, sigma, libre, plancher, rasant = modeles_mats(d, m)[RETENU]
    cout, candidats, teinte = aj.couts(d, m, n, ok, sigma, libre, plancher, rasant, metaux=metaux)
    n_mesures = aj.nombre_de_mesures(d, n, ok, rasant)
    assez = n_mesures >= MESURES_MINI
    etapes = aj.regrouper(cout[assez], K_MAX)
    k = aj.nombre_de_materiaux(etapes, GAIN_MINI)
    choisis = etapes[k - 1][1]
    matrice = cout.matrice(choisis) if isinstance(cout, aj.Couts) else cout[:, choisis]
    u = np.zeros((len(tous), k))
    u[vus] = aj.vraisemblance(matrice, n_mesures)
    etiquettes = aj.couper(u, aj.graphe_voisins(tous, VOISINS), lam)
    totaux = np.array([e[2] for e in etapes])
    seul = matrice.min(1)[assez]
    gris = cout.gris if isinstance(cout, aj.Couts) else cout
    return etiquettes, {
        "points": int(len(tous)),
        "part_vus": round(float(vus.mean()), 4),
        "sigma_diffus": sigma,
        "k_estime": k,
        "gains": np.round((totaux[:-1] - totaux[1:]) / totaux[-1], 4).tolist(),
        "materiaux": [[round(x, 3) for x in aj.decrire(c, candidats)] for c in choisis],
        "effectifs": np.bincount(etiquettes, minlength=k).tolist(),
        "residu_relatif_median": round(float(np.median(np.sqrt(seul / np.maximum(gris[assez, 0], 1e-30)))), 4),
    }


def image_pose(nom, t, k, led=None):
    """Somme des 30 images de la pose (ou une LED), pour l'affichage."""
    leds = range(30) if led is None else [led]
    if nom.startswith("sphere_"):
        z = _vue(nom.split("_")[1], k)
        return sum(z["images"][l].astype(np.float32) for l in leds), z["origine"]
    objet, tier = nom.split("_")
    dossier = racine() / "martine" / objet / "mvps" / tier / "images" / f"pose_{k:02d}"
    return sum(lire_exr(dossier / f"lighting_{l:02d}.exr") for l in leds), np.zeros(2, int)


def tracer(noms, poses, etiquettes, decoupes, chemin, n_vues=3):
    """Pour chaque objet, quelques poses : la photo, puis les matériaux trouvés posés sur les points visibles."""
    fig, axes = plt.subplots(len(noms), 2 * n_vues, figsize=(4 * n_vues * 2, 4 * len(noms)), squeeze=False)
    for r, (nom, (t, tires), lab) in enumerate(zip(noms, poses, decoupes)):
        obs_pose, obs_point = np.asarray(t["obs_pose"]), np.asarray(t["obs_point"])
        dans = np.isin(obs_point, tires)
        comptes = np.bincount(obs_pose[dans], minlength=int(obs_pose.max()) + 1)
        for c, k in enumerate(np.argsort(comptes)[::-1][: n_vues * 7 : 7]):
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
    ap.add_argument("--echelle", type=float, required=True, help="réflectance absolue par unité de rvb/E")
    ap.add_argument("--sans-metaux", action="store_true")
    ap.add_argument("--sortie", type=Path, default=Path("runs/E013_etape_c"))
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    d, tous, vus, poses = charger_noms(a.noms, a.points)
    etiquettes, r = segmenter(d, tous, vus, a.echelle, not a.sans_metaux)
    bornes = np.cumsum([0] + [len(p[1]) for p in poses])
    decoupes = [etiquettes[bornes[j] : bornes[j + 1]] for j in range(len(a.noms))]
    r["par_objet"] = {nom: np.bincount(e, minlength=r["k_estime"]).tolist() for nom, e in zip(a.noms, decoupes)}
    cle = "+".join(a.noms) + ("_sans_metaux" if a.sans_metaux else "")
    (a.sortie / f"{cle}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    np.save(a.sortie / f"{cle}_etiquettes.npy", etiquettes)
    tracer(a.noms, poses, etiquettes, decoupes, a.sortie / f"{cle}.png")
    print(json.dumps(r, ensure_ascii=False))
