"""E021 : profils du taux de pics d'E018, selon l'angle au reflet, le diffus du point et les masques de propriétés.

Ne décide rien : mêmes pics et même bande que `matseg.pics`, comptés autrement. Classes figées dans la fiche E021.

    uv run python -m matseg.profil lego_d8
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np

from matseg import pics

ANGLES = (0, 1, 1.5, 2, 3, 4, 6, 10)  # degrés, bornes des classes d'angle au reflet
PRES = 2.0  # degrés : « près du reflet »
CLASSES = 5


def par_angle(s, points=None):
    """Mesures et pics de la bande du reflet par classe d'angle. `points` : masque des points vus à garder."""
    z = s["reflet"] if points is None else s["reflet"] & points[s["point"]]
    c = np.digitize(s["theta"][z], ANGLES[1:-1])
    k = len(ANGLES) - 1
    return np.bincount(c, minlength=k), np.bincount(c[s["pic"][z]], minlength=k)


def par_diffus(s, points=None, classes=CLASSES):
    """Points à mesures rangés en classes de même effectif selon leur diffus. Par classe : bande entière et près du reflet."""
    n = len(s["diffus"])
    garde = np.bincount(s["point"][s["reflet"]], minlength=n) > 0
    garde &= np.ones(n, bool) if points is None else points
    classe = np.full(n, -1)
    classe[garde] = np.argsort(np.argsort(s["diffus"][garde], kind="stable")) * classes // max(int(garde.sum()), 1)
    c = classe[s["point"]]
    lignes = []
    for j in range(classes):
        bande, pres = s["reflet"] & (c == j), s["reflet"] & (c == j) & (s["theta"] < PRES)
        lignes.append(
            {
                "points": int((classe == j).sum()),
                "albedo_gris_median": round(float(np.median(s["diffus"][classe == j]) * math.pi), 4) if (classe == j).any() else None,
                "mesures": int(bande.sum()),
                "pics": int((bande & s["pic"]).sum()),
                "mesures_pres": int(pres.sum()),
                "pics_pres": int((pres & s["pic"]).sum()),
            }
        )
    return lignes


def par_morceau(s, morceau_vus, k):
    """Par morceau : mesures de la bande, mesures près du reflet, pics de la bande, pics près du reflet."""
    mo = morceau_vus[s["point"]]
    pres = s["reflet"] & (s["theta"] < PRES)
    return [np.bincount(mo[z], minlength=k) for z in (s["reflet"], pres, s["reflet"] & s["pic"], pres & s["pic"])]


if __name__ == "__main__":
    from matseg import etape_c
    from matseg.echelle import ECHELLE_RVB

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("noms", nargs="+", help="lego_d8, moka_pot_d8, sphere_specular... traités ensemble")
    ap.add_argument("--points", type=int, default=20000)
    ap.add_argument("--sortie", type=Path, default=Path("runs/E021_pics_lego"))
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    d, tous, vus, poses = etape_c.charger_noms(a.noms, a.points)
    s = pics.mesurer(d, (d["m"] * ECHELLE_RVB).astype(np.float32))
    _, detail = pics.etiqueter(s, tous, vus)
    zones = {"tout": np.ones(int(vus.sum()), bool)}
    if len(a.noms) == 1 and poses[0][0]["meta"].get("masques"):
        t, tires = poses[0]
        masques = {nom: np.asarray(t[f"masque_{nom}"])[tires][vus] for nom in t["meta"]["masques"]}
        zones.update(masques)
        zones["aucun_masque"] = ~np.any(list(masques.values()), 0)
    opaque = ~zones["transparent"] if "transparent" in zones else zones["tout"]
    r = {"scene": "+".join(a.noms), "points_vus": int(vus.sum()), "classes_d_angle_deg": list(ANGLES), "zones": {}}
    for nom, z in zones.items():
        mesures, p = par_angle(s, z)
        r["zones"][nom] = {"points": int(z.sum()), "mesures": mesures.tolist(), "pics": p.tolist()}
    r["par_diffus_hors_transparent"] = par_diffus(s, opaque)
    bande, pres, pb, pp = par_morceau(s, detail["morceau"][vus], len(detail["groupe"]))
    r["morceaux"] = [{"morceau": j, "mesures": int(bande[j]), "mesures_pres": int(pres[j]), "pics": int(pb[j]), "pics_pres": int(pp[j]), "groupe": int(detail["groupe"][j])} for j in range(len(bande))]
    (a.sortie / f"{r['scene']}_profil.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(r, ensure_ascii=False))
