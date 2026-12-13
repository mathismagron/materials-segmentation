"""E019 : descente au point à partir des pics d'E018.

Les morceaux d'E018 donnent les groupes et leur taux de pics. Chaque point reçoit ensuite son groupe à partir de ses
propres pics et de ceux de ses voisins, de deux façons : la coupe de graphe de la chaîne (`par_coupe`) et une fenêtre
glissante sans réglage de lissage (`par_fenetre`). Méthode et constantes figées dans la fiche E019 du tracker.

    uv run python -m matseg.descente moka_pot_d8
    uv run python -m matseg.descente --chimere moitie_0     # les deux sphères réelles réunies en un seul objet
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np

from matseg import ajustement as aj
from matseg import chaine, pics
from matseg.mesures import normer

LAM_REF = 3.0  # `chaine.LAM`, choisi en E011 sur `rock` à 5 000 points
ESPACEMENT_REF = 1.63  # mm, espacement médian entre points voisins de cette scène de réglage
CHIMERES = ("moitie_0", "moitie_90", "tache_boule", "tache_mate")
TAUX_BOULE = 2913 / 84160  # E018, pour le diagnostic à taux imposés


def compter(s, n):
    """Par point vu : mesures et pics de la bande du reflet (R, K) et de la bande témoin (Rt, Kt)."""
    return {c: np.bincount(s["point"][z], minlength=n) for c, z in (("R", s["reflet"]), ("K", s["reflet"] & s["pic"]), ("Rt", s["temoin"]), ("Kt", s["temoin"] & s["pic"]))}


def morceaux(tous, vus, c):
    """E018 à partir des comptes par point : groupe de chaque point par morceaux, et taux de pics de chaque groupe."""
    morceau, centres = pics.decouper(tous)
    mv, k = morceau[vus], len(centres)
    temoin = float(c["Kt"].sum() / max(c["Rt"].sum(), 1))
    groupe = pics.decider(np.bincount(mv, c["K"], k), np.bincount(mv, c["R"], k), temoin, centres)
    g = groupe[mv]
    taux = [max(c["K"][g == j].sum() / max(c["R"][g == j].sum(), 1), temoin, pics.TAUX_PLANCHER) for j in range(groupe.max() + 1)]
    return groupe[morceau], np.array(taux)


def cout(R, K, taux):
    """Coût en nats de R mesures dont K pics pour chaque taux : [points, groupes]."""
    return -(K[:, None] * np.log(taux) + (R - K)[:, None] * np.log1p(-taux))


def espacement(tous):
    return float(np.median(aj.cKDTree(tous).query(tous, 2)[0][:, 1]))


def par_coupe(tous, vus, c, taux, lam=None):
    """Variante A : coupe de graphe sur les coûts par point. Par défaut, `lam` suit la densité des points."""
    u = np.zeros((len(tous), len(taux)))
    u[vus] = cout(c["R"], c["K"], taux)
    lam = LAM_REF * ESPACEMENT_REF / espacement(tous) if lam is None else lam
    return aj.couper(u, aj.graphe_voisins(tous, chaine.VOISINS), lam)


def par_fenetre(tous, vus, c, taux, lot=2000):
    """Variante B : chaque point décide sur ses plus proches voisins, réunis jusqu'à `pics.MESURES_MINI` mesures."""
    R, K = np.zeros(len(tous)), np.zeros(len(tous))
    R[vus], K[vus] = c["R"], c["K"]
    arbre, kmax = aj.cKDTree(tous), min(len(tous), pics.POINTS_PAR_MORCEAU)
    etiquette, avis = np.zeros(len(tous), int), np.zeros(len(tous), bool)
    for a in range(0, len(tous), lot):
        idx = arbre.query(tous[a : a + lot], kmax)[1].reshape(-1, kmax)
        cr, ck = np.cumsum(R[idx], 1), np.cumsum(K[idx], 1)
        fin, lignes = np.argmax(cr >= pics.MESURES_MINI, 1), np.arange(len(idx))
        avis[a : a + lot] = cr[:, -1] >= pics.MESURES_MINI
        etiquette[a : a + lot] = cout(cr[lignes, fin], ck[lignes, fin], taux).argmin(1)
    if not avis.any():
        return np.zeros(len(tous), int)
    if not avis.all():
        etiquette[~avis] = etiquette[avis][aj.cKDTree(tous[avis]).query(tous[~avis])[1]]
    return etiquette


def chimere(forme, tous, vus, c):
    """Les deux sphères réunies en un seul objet, la boule d'un côté d'une frontière sans arête, la mate de l'autre.

    Renvoie les positions recentrées des points gardés, le masque des points gardés, la vérité (1 pour la boule) et
    le repère (axe moyen des zones couvertes, e1, e2).
    """
    m = len(tous) // 2
    R = np.zeros(len(tous))
    R[vus] = c["R"]
    positions = np.concatenate([q - q.mean(0) for q in (tous[:m], tous[m:])])
    u = normer(positions)
    axe = normer(sum(normer((u[z] * R[z][:, None]).sum(0)) for z in (slice(0, m), slice(m, None))))
    e1 = normer(np.cross(axe, [1.0, 0.0, 0.0] if abs(axe[0]) < 0.9 else [0.0, 1.0, 0.0]))
    e2 = np.cross(axe, e1)
    if forme.startswith("moitie"):
        boule = u @ (e1 if forme == "moitie_0" else e2) > 0
    else:
        dans = u @ ((axe + e1) / math.sqrt(2)) > math.cos(math.radians(20))
        boule = dans if forme == "tache_boule" else ~dans
    garde = boule == (np.arange(len(tous)) >= m)
    return positions[garde], garde, boule[garde].astype(int), (axe, e1, e2)


def juger(e, verite, a_mesures):
    """Nombre de groupes, et contre une vérité : ARI et part de chaque côté dans son groupe majoritaire."""
    r = {"k": int(len(np.unique(e))), "effectifs": np.bincount(e).tolist()}
    if verite is None:
        return r
    for nom, z in (("points_a_mesures", (verite >= 0) & a_mesures), ("tous_les_points", verite >= 0)):
        tables = [np.bincount(e[z & (verite == v)], minlength=e.max() + 1) for v in np.unique(verite[verite >= 0])]
        r[nom] = {
            "ari": round(aj.ari(e[z], verite[z]), 4),
            "par_cote": [t.tolist() for t in tables],
            "part_dans_son_groupe": [round(float(t.max() / max(t.sum(), 1)), 4) for t in tables],
            "groupes_distincts": len({int(t.argmax()) for t in tables}) == len(tables),
        }
    return r


def tracer_chimere(positions, repere, cartes, chemin):
    """La face couverte de la sphère chimère, vue le long de l'axe : une carte par étiquetage."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from matseg.bilan import ENCRE, SERIE

    axe, e1, e2 = repere
    face = positions @ axe > 0
    fig, axes = plt.subplots(1, len(cartes), figsize=(3.6 * len(cartes), 3.9), squeeze=False)
    for ax, (titre, e) in zip(axes[0], cartes.items()):
        ax.scatter(positions[face] @ e1, positions[face] @ e2, c=SERIE[e[face] % len(SERIE)], s=1.5, linewidths=0)
        ax.set_title(titre, loc="left", fontsize=9, color=ENCRE)
        ax.set_aspect("equal")
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(chemin, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    from matseg import etape_c
    from matseg.echelle import ECHELLE_RVB

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("noms", nargs="*", help="sphere_lambertian, sphere_specular, rock_d8, moka_pot_d8... traités ensemble")
    ap.add_argument("--chimere", choices=CHIMERES, help="les deux sphères réunies en un objet, avec cette frontière")
    ap.add_argument("--points", type=int, default=20000)
    ap.add_argument("--sortie", type=Path, default=Path("runs/E019_descente"))
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    noms = ["sphere_lambertian", "sphere_specular"] if a.chimere else a.noms
    d, tous, vus, poses = etape_c.charger_noms(noms, a.points)
    c = compter(pics.mesurer(d, (d["m"] * ECHELLE_RVB).astype(np.float32)), len(d["n0"]))
    bornes = np.cumsum([0] + [len(p[1]) for p in poses])
    verite, repere = None, None
    if a.chimere:
        tous, garde, verite, repere = chimere(a.chimere, tous, vus, c)
        c, vus = {nom: x[garde[vus]] for nom, x in c.items()}, vus[garde]
    elif len(noms) > 1:
        verite = np.repeat(np.arange(len(noms)), np.diff(bornes))
    elif noms == ["moka_pot_d8"]:
        verite = etape_c.annoter_moka(tous)
    a_mesures = np.zeros(len(tous), bool)
    a_mesures[vus] = c["R"] > 0
    depart, taux = morceaux(tous, vus, c)
    lam = LAM_REF * ESPACEMENT_REF / espacement(tous)
    r = {"scene": a.chimere or "+".join(noms), "points": int(len(tous)), "points_a_mesures": int(a_mesures.sum()), "espacement_mm": round(espacement(tous), 4), "lam": round(lam, 2), "taux_des_groupes": np.round(taux, 5).tolist()}
    etiquetages = {"morceaux": depart}
    if len(taux) > 1:
        etiquetages["coupe"] = par_coupe(tous, vus, c, taux)
        etiquetages["fenetre"] = par_fenetre(tous, vus, c, taux)
        etiquetages.update({f"coupe_lam_{x:g}": par_coupe(tous, vus, c, taux, x) for x in (1.0, 3.0, 10.0)})
    else:
        etiquetages["coupe"] = etiquetages["fenetre"] = depart
    if a.chimere:
        imposes = np.array([max(pics.TAUX_PLANCHER, float(c["Kt"].sum() / max(c["Rt"].sum(), 1))), TAUX_BOULE])
        etiquetages["coupe_taux_imposes"] = par_coupe(tous, vus, c, imposes)
        etiquetages["fenetre_taux_imposes"] = par_fenetre(tous, vus, c, imposes)
    r["etiquetages"] = {nom: juger(e, verite, a_mesures) for nom, e in etiquetages.items()}
    if noms == ["moka_pot_d8"] and len(taux) > 1:
        x, h = tous[:, 0], (tous - etape_c.MOKA_CENTRE) @ etape_c.MOKA_AXE
        zones = {"metal": verite == 0, "poignee": (verite == 1) & (x < -36), "bouton": (verite == 1) & (x >= -36)}
        r["part_dans_le_groupe_sans_reflet"] = {nom: {z: round(float((e[m] == taux.argmin()).mean()), 4) for z, m in zones.items()} for nom, e in etiquetages.items()}
    cle = f"{r['scene']}_{a.points}"
    (a.sortie / f"{cle}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    np.savez(a.sortie / f"{cle}_etiquettes.npz", **etiquetages)
    if a.chimere:
        cartes = {"vérité": verite, **{nom: etiquetages[nom] for nom in ("morceaux", "coupe", "fenetre", "fenetre_taux_imposes")}}
        tracer_chimere(tous, repere, cartes, a.sortie / f"{cle}.png")
    else:
        for nom in ("coupe", "fenetre"):
            e = etiquetages[nom]
            etape_c.tracer(noms, poses, e, [e[bornes[j] : bornes[j + 1]] for j in range(len(noms))], a.sortie / f"{cle}_{nom}.png")
    print(json.dumps(r, ensure_ascii=False))
