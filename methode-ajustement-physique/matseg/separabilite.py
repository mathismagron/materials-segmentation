"""E048 : plus petit écart de matériau que le dôme permet de séparer, couleur diffuse éliminée (Q15, S15, P8).

Simulation par point sur une sphère, sans données réelles ni rendu. Le dispositif imite MARTINE d'après
`docs/martine.md` : trois anneaux de 10 LED à 18°, 32° et 44° de l'axe de visée, à 630 mm de l'objet, fixés à la
caméra, et 84 poses sur une calotte de 20° à 70° d'élévation. Deux variantes : une seule vue, et les mêmes 30 LED
écartées plus loin de l'axe (25°, 50°, 75°).

L'observateur est le meilleur test possible pour la famille de modèles de la méthode (borne haute) : rapport de
vraisemblance entre « une seule matière » et « deux matières » pour deux zones voisines. Chaque point garde une
couleur diffuse libre par canal, éliminée par le calcul. Une matière est un lobe GGX (rugosité prise sur une grille)
et une force de reflet par canal, partagée par la zone. Le seuil est pris sur des placebos : deux zones de la même
matière, mêmes positions, mêmes couleurs, même bruit. La puissance est la part des paires de matières différentes
au-dessus du seuil.

Ce qui n'est pas simulé : inter-réflexions et ombres portées (la sphère est convexe), intégration sur le pixel
autrement que par un élargissement du lobe, anisotropie des LED (supposée calibrée), BRDF mesurées (MERL n'est pas
joignable depuis la machine de l'essai).
"""

import argparse
import csv
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy import sparse

from matseg import ajustement as aj
from matseg.diffus import oren_nayar
from matseg.dome import IDENTIFIABLE
from matseg.etape_b import BRUIT_NOIR, COULEURS
from matseg.hors_famille import beckmann, champ_lisse
from matseg.mesures import normer

RAYON = 30.0  # mm, comme les sphères de calibration de MARTINE
DISTANCE_CAMERA = 700.0
DISTANCE_LED = 630.0  # médiane mesurée sur `lego` : 628 mm (E007)
GRILLE = np.geomspace(0.01, 1.0, 50)  # pas de 1,099 entre deux rugosités
ACIER = (0.56, 0.57, 0.58)
OR = (1.0, 0.71, 0.29)
F0_PLASTIQUE = 0.04
BLANC = 0.8  # albédo du blanc de la palette

DISPOSITIFS = {
    "martine": {"anneaux": (18, 32, 44), "poses": "calotte"},
    "une_vue": {"anneaux": (18, 32, 44), "poses": "une"},
    "large": {"anneaux": (25, 50, 75), "poses": "calotte"},
}

BRUITS = {
    # bruit de mesure seul, modèle exact
    "ideal": {"normale_deg": 0.0, "gain": 0.0, "flou": 0.0, "saturation": None, "hors_famille": False},
    # erreur de normale après affinement (0,6 à 1,8°, etat-et-perspectives section 4), gains des LED à 3 %,
    # lobe élargi par le pixel (alpha ~ 0,03, même section), saturation à 10 fois le diffus blanc
    "realiste": {"normale_deg": 1.5, "gain": 0.03, "flou": 0.03, "saturation": 10 * BLANC / np.pi, "hors_famille": False},
    # en plus : lobe de Beckmann, Fresnel de Schlick et baisse du diffus aux angles rasants (E015)
    "hors_famille": {"normale_deg": 1.5, "gain": 0.03, "flou": 0.03, "saturation": 10 * BLANC / np.pi, "hors_famille": True},
    # normale non affinée, celle d'un maillage bruité (E015, E016)
    "pessimiste": {"normale_deg": 5.0, "gain": 0.03, "flou": 0.03, "saturation": 10 * BLANC / np.pi, "hors_famille": True},
}


def materiau(alpha, f0, metal=False, sigma_diffus=0.0):
    return {"alpha": float(alpha), "f0": tuple(float(x) for x in np.broadcast_to(f0, 3)), "metal": metal, "sigma": sigma_diffus}


def melange(t):
    return tuple((1 - t) * a + t * b for a, b in zip(ACIER, OR))


# Chaque scénario : une matière de base et des matières qui s'en écartent de `ecart`.
SCENARIOS = {
    "rugosite_0.05": (materiau(0.05, F0_PLASTIQUE), [(r, materiau(0.05 * r, F0_PLASTIQUE)) for r in (1.1, 1.2, 1.35, 1.5, 2, 3)]),
    "rugosite_0.15": (materiau(0.15, F0_PLASTIQUE), [(r, materiau(0.15 * r, F0_PLASTIQUE)) for r in (1.1, 1.2, 1.35, 1.5, 2, 3)]),
    "rugosite_0.4": (materiau(0.4, F0_PLASTIQUE), [(r, materiau(min(0.4 * r, 1.0), F0_PLASTIQUE)) for r in (1.1, 1.2, 1.35, 1.5, 2, 2.5)]),
    "force_0.15": (materiau(0.15, F0_PLASTIQUE), [(r, materiau(0.15, F0_PLASTIQUE * r)) for r in (1.1, 1.25, 1.5, 2, 3)]),
    "acier_or_0.15": (materiau(0.15, ACIER, True), [(t, materiau(0.15, melange(t), True)) for t in (0.05, 0.1, 0.2, 0.4, 1.0)]),
    "diffus_mat": (materiau(0.5, F0_PLASTIQUE), [(s, materiau(0.5, F0_PLASTIQUE, sigma_diffus=s)) for s in (0.1, 0.2, 0.3, 0.5)]),
}
TAILLES = (1, 5, 20, 80, 320)  # points par zone. Sur 2 000 points, un point couvre 5,7 mm² de la sphère de 30 mm


def fibonacci(n):
    k = np.arange(n) + 0.5
    z = 1 - 2 * k / n
    phi = np.pi * (1 + 5**0.5) * k
    r = np.sqrt(1 - z * z)
    return np.stack([r * np.cos(phi), r * np.sin(phi), z], 1)


def dispositif(nom):
    """Centres des caméras (P, 3) et positions des LED (P, L, 3) dans le repère de l'objet, en mm."""
    d = DISPOSITIFS[nom]
    if d["poses"] == "une":
        poses = [(45.0, 0.0)]
    else:  # 7 élévations × 12 azimuts, décalés d'une élévation à l'autre (supposition, l'ordre réel n'est pas utilisé)
        poses = [(e, a + 15 * (i % 2)) for i, e in enumerate(np.linspace(20, 70, 7)) for a in range(0, 360, 30)]
    cams, leds = [], []
    for e, a in poses:
        e, a = np.radians(e), np.radians(a)
        vers_cam = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])
        droite = normer(np.cross(vers_cam, [0, 0, 1.0]))
        haut = np.cross(droite, vers_cam)
        ld = []
        for r, theta in enumerate(d["anneaux"]):  # décalage de 12° entre anneaux : supposition
            for j in range(10):
                phi = np.radians(36 * j + 12 * r)
                t = np.radians(theta)
                ld.append(np.cos(t) * vers_cam + np.sin(t) * (np.cos(phi) * droite + np.sin(phi) * haut))
        cams.append(DISTANCE_CAMERA * vers_cam)
        leds.append(DISTANCE_LED * np.array(ld))
    return np.array(cams), np.array(leds)


def observations(nom, n_points):
    """Mesures possibles de chaque point (vu, éclairé selon la normale nominale), triées par point."""
    x = fibonacci(n_points)
    n = x.copy()
    x = RAYON * x
    cams, leds = dispositif(nom)
    v = normer(cams[None] - x[:, None])  # (N, P, 3)
    l = leds[None] - x[:, None, None]  # (N, P, L, 3)
    l = l / np.linalg.norm(l, axis=-1, keepdims=True)
    nv = np.einsum("npi,ni->np", v, n)
    nl = np.einsum("npli,ni->npl", l, n)
    ok = (nv > 0.1)[..., None] & (nl > 0.05)
    i, p, k = np.nonzero(ok)
    d = {
        "i": i,
        "led": k,
        "l": l[i, p, k].astype(np.float32),
        "v": v[i, p].astype(np.float32),
        "n0": n,
        "x": x,
        "n_points": n_points,
        "n_led": leds.shape[1],
    }
    d["lv"] = np.einsum("ki,ki->k", d["l"], d["v"])
    nl0, nv0, nh0 = angles(d, n)
    d["d"] = (nl0 / np.pi).astype(np.float32)
    d["g"] = np.stack([aj.ggx(nl0, nv0, nh0, a) for a in GRILLE], 1).astype(np.float32)
    # exposé au reflet : au moins 2 mesures à moins de 10° de la direction miroir (définition d'E007, IDENTIFIABLE)
    proches = nh0 > np.cos(np.radians(IDENTIFIABLE["seuil_deg"]))
    d["expose"] = np.bincount(i[proches], minlength=n_points) >= IDENTIFIABLE["mesures_dans_le_reflet"]
    return d


def angles(d, n):
    ni = n[d["i"]]
    h = normer(d["l"] + d["v"])
    return (np.einsum("ki,ki->k", d["l"], ni), np.clip(np.einsum("ki,ki->k", d["v"], ni), 1e-3, None), np.einsum("ki,ki->k", h, ni))


def couleurs(d, rng, n_taches=12):
    """Taches de couleur sur la surface, tirées dans la palette d'E010 (blanc, rouge, noir), sans lien avec la matière."""
    graines = fibonacci(4 * n_taches)[rng.choice(4 * n_taches, n_taches, replace=False)]
    return COULEURS[rng.integers(len(COULEURS), size=n_taches)][np.argmax(d["n0"] @ graines.T, 1)]


def nuisances(d, bruit, graine):
    """Ce qui ne dépend pas de la matière : couleurs, vraies normales, gains des LED. Les mêmes pour toutes les matières."""
    rng = np.random.default_rng(graine)
    rho = couleurs(d, rng)
    n = d["n0"]
    if bruit["normale_deg"]:
        champ = 0.8 * champ_lisse(d["x"], rng) + 0.6 * rng.standard_normal(n.shape)
        n = normer(n + np.tan(np.radians(bruit["normale_deg"])) / 1.177 * champ)
    gain = 1 + bruit["gain"] * rng.standard_normal(d["n_led"])
    return {"rho": rho, "n": n, "gain": gain, "graine": graine}


def simuler(d, mat, bruit, nuis):
    """Valeurs en réflectance absolue (BRDF × n·l), (K, 3)."""
    rng = np.random.default_rng(nuis["graine"] + 7919)
    nl, nv, nh = angles(d, nuis["n"])
    alpha = np.hypot(mat["alpha"], bruit["flou"])
    f0 = np.asarray(mat["f0"])
    if bruit["hors_famille"]:
        vh = np.sqrt(np.clip((1 + d["lv"]) / 2, 0, 1))
        fresnel = f0 + (1 - f0) * ((1 - vh) ** 5)[:, None]
        lobe = beckmann(nl, nv, nh, vh, alpha)
    else:
        fresnel = np.broadcast_to(f0, (len(nl), 3))
        lobe = aj.ggx(nl, nv, nh, alpha)
    y = fresnel * lobe[:, None]
    if not mat["metal"]:
        c = np.clip(nl, 0, 1)
        diffus = c / np.pi
        if mat["sigma"]:
            diffus = diffus * oren_nayar(c, nv, d["lv"], mat["sigma"])
        if bruit["hors_famille"]:
            diffus = diffus * (1 - 0.55 * (1 - c) ** 5) * (1 - 0.55 * (1 - nv) ** 5)
        y = y + nuis["rho"][d["i"]] * diffus[:, None]
    y = y * nuis["gain"][d["led"]][:, None]
    y = y * (1 + 0.02 * rng.standard_normal(y.shape)) + BRUIT_NOIR * rng.standard_normal(y.shape)
    return y


def statistiques(d, y, bruit, erreur_modele=0.0):
    """Par point et par canal : ce qui reste du coût une fois la couleur diffuse éliminée, pour chaque rugosité.

    Pour un point, le modèle d'un canal est y = rho d + F0 g. rho s'élimine : a = |y|² − <d,y>²/|d|²,
    b = <g,y> − <d,g><d,y>/|d|², c = |g|² − <d,g>²/|d|². Une zone de force F0 partagée coûte alors
    sum(a) − max(sum(b), 0)² / sum(c), au mieux sur F0 ≥ 0.

    `erreur_modele` : écart relatif que l'observateur attend entre son modèle et les mesures, ajouté au bruit de
    2 % dans les poids. 0 : l'observateur croit son modèle exact.
    """
    relatif = np.hypot(0.02, erreur_modele)
    garde = np.ones(len(y), bool)
    if bruit["saturation"]:
        garde = y.max(1) <= bruit["saturation"]
    n, k = d["n_points"], len(y)
    g = d["g"].astype(np.float64)
    a, b, c = np.zeros((n, 3)), np.zeros((n, len(GRILLE), 3)), np.zeros((n, len(GRILLE), 3))
    for canal in range(3):
        w = garde / ((relatif * np.clip(y[:, canal], 0, None)) ** 2 + BRUIT_NOIR**2)
        somme = sparse.csr_matrix((np.ones(k), (d["i"], np.arange(k))), shape=(n, k))
        yc, dd = y[:, canal], d["d"].astype(np.float64)
        s = lambda x: somme @ x  # noqa: E731
        sdd, sdy, syy = s(w * dd * dd), s(w * dd * yc), s(w * yc * yc)
        sdg, sgg, sgy = s((w * dd)[:, None] * g), s(w[:, None] * g * g), s((w * yc)[:, None] * g)
        sdd = np.where(sdd > 0, sdd, np.inf)
        a[:, canal] = syy - sdy**2 / sdd
        b[:, :, canal] = sgy - sdg * (sdy / sdd)[:, None]
        c[:, :, canal] = sgg - sdg**2 / sdd[:, None]
    utiles = np.bincount(d["i"][garde], minlength=n) >= 10
    return {"a": a, "b": b, "c": np.clip(c, 1e-30, None), "utiles": utiles}


def cout(st, zone):
    A, B, C = st["a"][zone].sum(0), st["b"][zone].sum(0), st["c"][zone].sum(0)
    return (A[None] - np.clip(B, 0, None) ** 2 / C).sum(1).min()


def cout_union(st1, z1, st2, z2):
    A = st1["a"][z1].sum(0) + st2["a"][z2].sum(0)
    B = st1["b"][z1].sum(0) + st2["b"][z2].sum(0)
    C = st1["c"][z1].sum(0) + st2["c"][z2].sum(0)
    return (A[None] - np.clip(B, 0, None) ** 2 / C).sum(1).min()


def gain(st1, z1, st2, z2):
    """Gain de deux matières sur une : statistique du rapport de vraisemblance, toujours positive."""
    return cout_union(st1, z1, st2, z2) - cout(st1, z1) - cout(st2, z2)


def placements(d, utiles, taille, n_essais, rng):
    """Deux zones voisines de `taille` points utiles chacune, à des positions tirées au hasard."""
    idx = np.nonzero(utiles)[0]
    if len(idx) < 2 * taille + 2:
        return []
    beta = np.arccos(np.clip(1 - 2 * taille / d["n_points"], -1, 1))
    out = []
    for _ in range(n_essais):
        c1 = d["n0"][rng.choice(idx)]
        t = normer(np.cross(c1, rng.standard_normal(3)))
        c2 = np.cos(2 * beta) * c1 + np.sin(2 * beta) * t
        o1 = idx[np.argsort(-(d["n0"][idx] @ c1))]
        z1 = o1[:taille]
        reste = np.setdiff1d(idx, z1)
        z2 = reste[np.argsort(-(d["n0"][reste] @ c2))[:taille]]
        out.append((z1, z2))
    return out


# Écart relatif que l'observateur attend entre son modèle et les mesures. « naif » : modèle cru exact, poids du seul
# bruit de 2 %. « robuste » : 10 % d'erreur de modèle attendue, ordre de grandeur des résidus réels (E016).
OBSERVATEURS = {"naif": 0.0, "robuste": 0.1}


def tache(args):
    """Toutes les matières d'un scénario sur une réplique de nuisances : gains des placebos et des paires.

    Les mêmes placements servent aux deux observateurs, aux placebos et aux paires.
    """
    nom_disp, nom_bruit, nom_scen, rep, n_points, n_essais = args
    d = OBS.setdefault((nom_disp, n_points), observations(nom_disp, n_points))
    bruit = BRUITS[nom_bruit]
    base, ecarts = SCENARIOS[nom_scen]
    nuis = nuisances(d, bruit, graine=1000 * rep + 17)
    y_base = simuler(d, base, bruit, nuis)
    y_autres = [(e, simuler(d, m, bruit, nuis)) for e, m in ecarts]
    res = {}
    for obs, em in OBSERVATEURS.items():
        st_base = statistiques(d, y_base, bruit, em)
        st_autres = [(e, statistiques(d, y, bruit, em)) for e, y in y_autres]
        res[obs] = lignes(d, st_base, st_autres, n_essais, np.random.default_rng(rep))
    return nom_disp, nom_bruit, nom_scen, rep, res


def lignes(d, st_base, st_autres, n_essais, rng):
    res = []
    for taille in TAILLES:
        utiles = st_base["utiles"] & np.logical_and.reduce([s["utiles"] for _, s in st_autres])
        for z1, z2 in placements(d, utiles, taille, n_essais, rng):
            ligne = {"taille": taille, "expose": float(min(d["expose"][z1].mean(), d["expose"][z2].mean())),
                     "placebo_base": gain(st_base, z1, st_base, z2)}
            for e, st in st_autres:
                ligne[f"placebo_{e}"] = gain(st, z1, st, z2)
                ligne[f"paire_{e}"] = gain(st_base, z1, st, z2)
            res.append(ligne)
    return res


OBS = {}


STRATES = {"toutes": lambda e: True, "exposees": lambda e: e >= 0.8, "peu_exposees": lambda e: e < 0.8}


def resumer(lignes, ecarts, niveau=0.95, strate="toutes"):
    """Seuil des placebos à 5 % de fausses séparations, puis puissance de chaque écart, par taille de zone.

    `strate` : toutes les paires de zones, celles dont les deux zones ont au moins 80 % de points exposés au reflet,
    ou les autres. Le seuil est pris sur les placebos de la même strate.
    """
    resume = []
    for taille in TAILLES:
        z = [li for li in lignes if li["taille"] == taille and STRATES[strate](li["expose"])]
        if len(z) < 20:
            continue
        base = np.array([li["placebo_base"] for li in z])
        for e in ecarts:
            autre = np.array([li[f"placebo_{e}"] for li in z])
            seuil = max(np.quantile(base, niveau), np.quantile(autre, niveau))
            paire = np.array([li[f"paire_{e}"] for li in z])
            resume.append({"strate": strate, "taille": taille, "ecart": e, "puissance": float((paire > seuil).mean()), "n": len(z),
                           "seuil": float(seuil), "gain_median": float(np.median(paire))})
    return resume


def ecart_minimal(resume, taille, puissance=0.9):
    """Plus petit écart testé dont la puissance atteint 0,9 à cette taille de zone (None si aucun)."""
    ok = [r["ecart"] for r in resume if r["taille"] == taille and r["puissance"] >= puissance]
    return min(ok) if ok else None


def tracer(resumes, chemin):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    scen = list(SCENARIOS)
    fig, axes = plt.subplots(len(resumes), len(scen), figsize=(3.1 * len(scen), 2.6 * len(resumes)), squeeze=False)
    bleus = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#0e3d7e"]
    for li, (cle, par_scen) in enumerate(resumes.items()):
        for co, s in enumerate(scen):
            ax = axes[li, co]
            for t, couleur in zip(TAILLES, bleus):
                r = [x for x in par_scen.get(s, []) if x["taille"] == t]
                if r:
                    ax.plot([x["ecart"] for x in r], [x["puissance"] for x in r], "o-", color=couleur, ms=3, lw=1.2, label=f"{t} pt")
            ax.axhline(0.9, color="#999999", lw=0.6, ls=":")
            ax.set_ylim(-0.03, 1.03)
            if s != "acier_or_0.15" and s != "diffus_mat":
                ax.set_xscale("log")
            ax.set_title(f"{s}\n{cle}", fontsize=7)
            ax.tick_params(labelsize=6)
            if co == 0:
                ax.set_ylabel("puissance", fontsize=7)
    axes[0, 0].legend(fontsize=6, frameon=False)
    fig.tight_layout()
    fig.savefig(chemin, dpi=130)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--configs", nargs="+", default=["martine:ideal", "martine:realiste", "martine:hors_famille",
                                                    "martine:pessimiste", "une_vue:realiste", "large:realiste"],
                   help="dispositif:bruit")
    p.add_argument("--scenarios", nargs="+", default=list(SCENARIOS))
    p.add_argument("--repliques", type=int, default=8)
    p.add_argument("--essais", type=int, default=25, help="placements par réplique et par taille")
    p.add_argument("--points", type=int, default=2000)
    p.add_argument("--processus", type=int, default=4)
    p.add_argument("--sortie", default="runs/E048")
    a = p.parse_args()
    sortie = Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    taches = [(*c.split(":"), s, r, a.points, a.essais) for c in a.configs for s in a.scenarios for r in range(a.repliques)]
    brut = {}
    with ProcessPoolExecutor(a.processus) as ex:
        for nd, nb, ns, rep, res in ex.map(tache, taches):
            for obs, li in res.items():
                brut.setdefault(f"{nd}:{nb}:{obs}", {}).setdefault(ns, []).extend(li)
            print(f"{nd}:{nb} {ns} réplique {rep} ({time.time() - t0:.0f} s)", flush=True)
    (sortie / "brut.json").write_text(json.dumps(brut))
    resumes = {f"{c}:{strate}": {s: resumer(li, [e for e, _ in SCENARIOS[s][1]], strate=strate) for s, li in par.items()}
               for c, par in brut.items() for strate in STRATES}
    with open(sortie / "resume.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["config", "scenario", "taille", "ecart", "puissance", "n", "seuil", "gain_median"])
        for c, par in resumes.items():
            for s, rs in par.items():
                for r in rs:
                    w.writerow([c, s, r["taille"], r["ecart"], f"{r['puissance']:.3f}", r["n"], f"{r['seuil']:.4g}", f"{r['gain_median']:.4g}"])
    minimaux = {c: {s: {t: ecart_minimal(rs, t) for t in TAILLES} for s, rs in par.items()} for c, par in resumes.items()}
    (sortie / "ecart_minimal.json").write_text(json.dumps(minimaux, indent=1))
    (sortie / "arguments.json").write_text(json.dumps(vars(a), indent=1))
    for strate in STRATES:
        tracer({c: r for c, r in resumes.items() if c.endswith(":" + strate)}, sortie / f"puissance_{strate}.png")
    print(json.dumps(minimaux, indent=1))
    print(f"fini en {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
