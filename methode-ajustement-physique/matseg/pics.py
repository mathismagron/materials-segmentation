"""E018 : preuve par pics de reflet net, mise en commun par morceaux de surface.

Un pic est une mesure proche du reflet qui double la prédiction mate de son point. Le taux de pics d'un morceau de
surface, découpé par la position seule, décide du nombre de matériaux. Rien ne passe par le résidu d'un ajustement ni
par une normale estimée. Statistique, règle et constantes figées dans la fiche E018 du tracker, avant le calcul.

    uv run python -m matseg.pics sphere_lambertian sphere_specular
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.cluster.vq import kmeans2

from matseg.mesures import SATURE, normer

CONE = 10.0  # degrés : bande du reflet, le seuil de Q18
LOIN = 20.0  # degrés : au-delà, diffus seul et bande témoin
EXCES_MINI = 0.1  # réflectance absolue, un tiers du diffus d'une surface blanche de face
MESURES_LOIN_MINI = 30
POINTS_PAR_MORCEAU = 2500
MESURES_MINI = 2000  # mesures dans la bande du reflet pour qu'un morceau donne un avis
TAUX_PLANCHER = 0.001
RAPPORT = 3.0
SENSIBILITE = [(g, POINTS_PAR_MORCEAU) for g in range(1, 5)] + [(0, 1250), (0, 5000)]


def mesurer(d, m, *, doublement=True):
    """Pics et bandes du reflet et du témoin. E037 retire le doublement et garde le seul seuil absolu."""
    n, i = len(d["n0"]), d["i"]
    n0 = d["n0"][i].astype(np.float32)
    h = normer(d["l"] + d["v"][:, None].astype(np.float32))
    theta = np.degrees(np.arccos(np.clip(np.einsum("nki,ni->nk", h, n0), -1, 1)))
    p = np.clip(np.einsum("nki,ni->nk", d["l"], n0), 0, None)
    gris = m.mean(-1)
    point = np.broadcast_to(i[:, None], p.shape)
    base = (d["drapeaux"] == 0) & (theta > LOIN) & (p > 0.1)
    a = np.bincount(point[base], (gris * p)[base], n) / np.maximum(np.bincount(point[base], (p * p)[base], n), 1e-30)
    assez = np.bincount(point[base], minlength=n) >= MESURES_LOIN_MINI
    mat = np.clip(a, 0, None)[i][:, None] * p
    retenue = ((d["drapeaux"] & ~np.uint8(SATURE)) == 0) & (p > 0.2) & assez[i][:, None]
    pic = gris - mat >= (np.maximum(mat, EXCES_MINI) if doublement else EXCES_MINI)
    return {"pic": pic, "reflet": retenue & (theta <= CONE), "temoin": retenue & (theta > LOIN), "point": point, "theta": theta, "sature": d["drapeaux"] == SATURE, "diffus": np.clip(a, 0, None)}


def decouper(tous, graine=0, points_par_morceau=POINTS_PAR_MORCEAU):
    """Morceaux de surface par k-moyennes sur la position seule : numéro de morceau de chaque point, et centres."""
    centres, morceau = kmeans2(tous, max(1, round(len(tous) / points_par_morceau)), minit="++", seed=graine)
    return morceau, centres


def compter(s, morceau_vus, k):
    """Par morceau et par bande : nombre de pics et nombre de mesures."""
    mo = morceau_vus[s["point"]]
    return {b: (np.bincount(mo[s[b] & s["pic"]], minlength=k), np.bincount(mo[s[b]], minlength=k)) for b in ("reflet", "temoin")}


def decider(pics, mesures, taux_temoin, centres):
    """Groupe de chaque morceau : tri par taux de pics, coupure quand deux taux voisins diffèrent d'un facteur RAPPORT."""
    taux = np.maximum(pics / np.maximum(mesures, 1), max(taux_temoin, TAUX_PLANCHER))
    avis = np.flatnonzero(mesures >= MESURES_MINI)
    groupe = np.zeros(len(taux), int)
    if len(avis) == 0:
        return groupe
    ordre = avis[np.argsort(taux[avis], kind="stable")]
    groupe[ordre] = np.concatenate([[0], np.cumsum(taux[ordre][1:] / taux[ordre][:-1] >= RAPPORT)])
    sans = np.setdiff1d(np.arange(len(taux)), avis)
    groupe[sans] = groupe[avis[np.linalg.norm(centres[sans][:, None] - centres[avis][None], axis=2).argmin(1)]]
    return groupe


def etiqueter(s, tous, vus, graine=0, points_par_morceau=POINTS_PAR_MORCEAU):
    """Découpe, compte et décide. Renvoie le groupe de chaque point et le détail par morceau."""
    morceau, centres = decouper(tous, graine, points_par_morceau)
    c = compter(s, morceau[vus], len(centres))
    taux_temoin = float(c["temoin"][0].sum() / max(c["temoin"][1].sum(), 1))
    groupe = decider(*c["reflet"], taux_temoin, centres)
    return groupe[morceau], {"morceau": morceau, "groupe": groupe, "taux_temoin": taux_temoin, **c}


def part_de_points(s, morceau_vus, k):
    """Rapportée sans décider : part des points à pic parmi ceux qui ont au moins 2 mesures dans la bande du reflet."""
    n = len(morceau_vus)
    testable = np.bincount(s["point"][s["reflet"]], minlength=n) >= 2
    a_pic = np.bincount(s["point"][s["reflet"] & s["pic"]], minlength=n) > 0
    return np.bincount(morceau_vus[testable & a_pic], minlength=k) / np.maximum(np.bincount(morceau_vus[testable], minlength=k), 1), np.bincount(morceau_vus[testable], minlength=k)


def par_objet(etiquettes, bornes, noms):
    k = int(etiquettes.max()) + 1
    return {nom: np.bincount(etiquettes[bornes[j] : bornes[j + 1]], minlength=k).tolist() for j, nom in enumerate(noms)}


def tracer(noms, detail, objet_du_morceau, chemin):
    """Taux de pics de chaque morceau, triés, colorés par groupe. Un morceau sans avis est hachuré."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from matseg.bilan import ENCRE, ENCRE_2, GRILLE, SERIE

    pics, mesures = detail["reflet"]
    plancher = max(detail["taux_temoin"], TAUX_PLANCHER)
    taux = np.maximum(pics / np.maximum(mesures, 1), plancher)
    ordre = np.lexsort((taux, mesures < MESURES_MINI))
    fig, ax = plt.subplots(figsize=(max(6, 0.55 * len(taux) + 2), 4))
    for x, j in enumerate(ordre):
        avis = mesures[j] >= MESURES_MINI
        ax.bar(x, 100 * taux[j], color=SERIE[detail["groupe"][j] % len(SERIE)], alpha=1.0 if avis else 0.35, hatch=None if avis else "//", edgecolor="white")
    ax.axhline(100 * plancher, color=ENCRE_2, lw=1, ls="--")
    ax.text(len(taux) - 0.5, 100 * plancher, " plancher", color=ENCRE_2, fontsize=8, va="bottom", ha="right")
    ax.set_yscale("log")
    ax.set_xticks(range(len(taux)), [f"{noms[objet_du_morceau[j]].replace('sphere_', '')[:6]}\n{j}" for j in ordre], fontsize=7)
    ax.set_ylabel("pics parmi les mesures à moins de 10° du reflet (%)", color=ENCRE, fontsize=9)
    ax.set_title(f"{' + '.join(noms)} : {int(detail['groupe'].max()) + 1} groupe(s). Une couleur par groupe, hachuré : sans avis", loc="left", fontsize=10, color=ENCRE)
    ax.grid(axis="y", color=GRILLE)
    ax.set_axisbelow(True)
    for cote in ("top", "right"):
        ax.spines[cote].set_visible(False)
    fig.tight_layout()
    fig.savefig(chemin, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    from matseg import ajustement as aj
    from matseg import etape_c
    from matseg.echelle import ECHELLE_RVB

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("noms", nargs="+", help="sphere_lambertian, sphere_specular, rock_d8, moka_pot_d8... traités ensemble")
    ap.add_argument("--points", type=int, default=20000)
    ap.add_argument("--sortie", type=Path, default=Path("runs/E018_pics_regions"))
    etape_c.option_verite(ap)
    a = ap.parse_args()
    etape_c.choisir_verite(a)
    a.sortie.mkdir(parents=True, exist_ok=True)
    d, tous, vus, poses = etape_c.charger_noms(a.noms, a.points)
    s = mesurer(d, (d["m"] * ECHELLE_RVB).astype(np.float32))
    bornes = np.cumsum([0] + [len(p[1]) for p in poses])
    etiquettes, detail = etiqueter(s, tous, vus)
    k_morceaux = len(detail["groupe"])
    objets = np.repeat(np.arange(len(a.noms)), np.diff(bornes))
    composition = np.stack([np.bincount(detail["morceau"][objets == j], minlength=k_morceaux) for j in range(len(a.noms))], 1)
    part, testables = part_de_points(s, detail["morceau"][vus], k_morceaux)
    r = {
        "k": int(etiquettes.max()) + 1,
        "points": int(len(tous)),
        "taux_temoin": round(detail["taux_temoin"], 6),
        "par_objet": par_objet(etiquettes, bornes, a.noms),
        "morceaux": [
            {
                "morceau": j,
                "points": composition[j].tolist(),
                "mesures_reflet": int(detail["reflet"][1][j]),
                "pics_reflet": int(detail["reflet"][0][j]),
                "taux": round(float(detail["reflet"][0][j] / max(detail["reflet"][1][j], 1)), 5),
                "taux_temoin": round(float(detail["temoin"][0][j] / max(detail["temoin"][1][j], 1)), 6),
                "avis": bool(detail["reflet"][1][j] >= MESURES_MINI),
                "groupe": int(detail["groupe"][j]),
                "points_testables": int(testables[j]),
                "part_de_points_a_pic": round(float(part[j]), 4),
            }
            for j in range(k_morceaux)
        ],
        "pics_par_groupe": [],
        "sensibilite": [],
    }
    for g in range(r["k"]):
        z = s["reflet"] & s["pic"] & (etiquettes[vus][s["point"]] == g)
        angles = s["theta"][z]
        r["pics_par_groupe"].append({"groupe": g, "pics": int(z.sum()), "angle_au_reflet_deg": np.round(np.percentile(angles, [50, 90, 99]), 2).tolist() if z.any() else None, "part_saturee": round(float(s["sature"][z].mean()), 3) if z.any() else None})
    for graine, taille in SENSIBILITE:
        e, _ = etiqueter(s, tous, vus, graine, taille)
        r["sensibilite"].append({"graine": graine, "points_par_morceau": taille, "k": int(e.max()) + 1, "par_objet": par_objet(e, bornes, a.noms)})
    if a.noms == ["moka_pot_d8"]:
        note = etape_c.verite_moka(tous)
        r["verite_moka"] = etape_c.VERITE_MOKA
        r["ari_annotation_plastique_metal"] = round(aj.ari(etiquettes[note >= 0], note[note >= 0]), 4)
        r["par_annotation"] = {nom: np.bincount(etiquettes[note == v], minlength=r["k"]).tolist() for v, nom in ((0, "metal"), (1, "plastique"))}
    cle = "+".join(a.noms)
    (a.sortie / f"{cle}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    np.save(a.sortie / f"{cle}_etiquettes.npy", etiquettes)
    tracer(a.noms, detail, composition.argmax(1), a.sortie / f"{cle}_taux.png")
    etape_c.tracer(a.noms, poses, etiquettes, [etiquettes[bornes[j] : bornes[j + 1]] for j in range(len(a.noms))], a.sortie / f"{cle}.png")
    print(json.dumps(r, ensure_ascii=False))
