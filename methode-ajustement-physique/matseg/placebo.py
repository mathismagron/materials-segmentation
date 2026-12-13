"""E030 : E027 dont le nombre de matériaux est décidé contre l'objet lui-même, par des frontières placebo.

Les mesures, les candidats, la coupe et la propagation sont ceux d'E027 (`matseg/lobes.py`), sans changement. Seule
s'ajoute une étape de fusion. Elle part des matériaux gardés par E027 et ne peut qu'en retirer.

Pourquoi (note `piste-decision-auto-calibree.md`, E028, E029) : sur le réel, un même matériau change d'aspect d'un
endroit à l'autre (normales du maillage, empreinte du pixel, écrêtage, calibration). Un seuil fixé sur le banc, où ces
écarts n'existent pas, laisse passer ces variations comme des matériaux. Ici, le seuil se lit sur l'objet :

1. Les poses sont coupées en deux moitiés (paires et impaires). Les sommes d'E027 sont calculées sur chaque moitié.
   Un lobe ajusté sur une moitié est jugé sur l'autre, puis l'inverse. Un écart qui ne se reproduit pas d'une moitié
   à l'autre ne compte pas.
2. Statistique d'une séparation entre deux zones : le gain relatif, sur la moitié réservée, de deux lobes contre un
   seul lobe commun (`gain`).
3. Deux matériaux voisins : on compare les deux bandes de part et d'autre de leur frontière. La loi nulle vient de
   frontières placebo, parallèles à la vraie, à l'intérieur de chaque matériau : mêmes voisinages, même géométrie,
   même variation lente d'aspect, mais pas de changement de matière. Une vraie frontière est un saut, une variation
   de nuisance est lente.
4. Deux matériaux sans frontière commune (deux objets, ou deux plages séparées par un troisième) : on compare les
   deux zones entières. La loi nulle vient de coupes par des plans aléatoires de chacune.
5. Une séparation est gardée si son gain dépasse `RAPPORT` fois le plus grand gain placebo. Sinon, la paire la moins
   séparée est fusionnée (le candidat qui a le moins de points est retiré), l'étiquetage d'E027 est refait, et on
   recommence.

Les constantes sont des choix de construction, fixés avant tout calcul (fiche E030 du suivi) : `RAPPORT`, la largeur
des bandes en espacements de points, le nombre de plans. Aucune n'est réglée sur le banc.
"""

import numpy as np
from scipy.spatial import cKDTree

from matseg import ajustement as aj
from matseg import chaine, lobes

RAPPORT = 2.0  # une vraie frontière doit au moins doubler le gain de la plus forte frontière placebo
LARGEUR = 3.0  # largeur d'une bande, en espacements médians entre points voisins
DECALAGES = (1, 2, 3)  # frontières placebo à 1, 2 et 3 largeurs de bande à l'intérieur de chaque matériau
PLANS = 10  # coupes placebo par des plans, pour deux matériaux sans frontière commune
POINTS_MINI = 20  # points par côté pour qu'une comparaison compte
GRAINE = 0


def moitie(d, garder):
    """Les mesures des poses `garder`, au format de `lobes.statistiques`. Les points ne changent pas."""
    lignes = garder[d["pose"]] if garder.dtype == bool else np.isin(d["pose"], garder)
    return {c: (v[lignes] if c in ("point", "pose", "m", "l", "v", "lv", "drapeaux") else v) for c, v in d.items()}


def sommes(S, idx):
    """Sommes d'E027 réunies sur un ensemble de points : le coût exact de tout lobe partagé par ces points."""
    return S["qq"][idx].sum(0), S["qs"][idx].sum(0), S["ss"][idx].sum(0)


def ajuster(s):
    """Meilleur lobe partagé (indice de largeur, amplitude par canal, positive) pour des sommes réunies."""
    qq, qs, ss = s
    A = np.clip(qs / np.maximum(ss[:, None], 1e-30), 0, None)
    reste = qq.sum() - (2 * A * qs - A * A * ss[:, None]).sum(1)
    j = int(reste.argmin())
    return j, A[j]


def cout(s, lobe):
    qq, qs, ss = s
    j, A = lobe
    return float(qq.sum() - (2 * A * qs[j] - A * A * ss[j]).sum())


def gain_sommes(a1, b1, a2, b2):
    """Comme `gain`, à partir des sommes déjà réunies : a pour la moitié A, b pour la moitié B, 1 et 2 les zones."""
    gains = []
    for s1, s2, t1, t2 in ((a1, a2, b1, b2), (b1, b2, a1, a2)):
        u = tuple(x + y for x, y in zip(s1, s2))
        tu = tuple(x + y for x, y in zip(t1, t2))
        separe = cout(t1, ajuster(s1)) + cout(t2, ajuster(s2))
        if separe <= 0:
            return np.nan
        gains.append((cout(tu, ajuster(u)) - separe) / separe)
    return float(np.mean(gains))


def gain(SA, SB, i1, i2):
    """Gain relatif de deux lobes contre un, jugé sur la moitié réservée, moyenné sur les deux sens.

    Positif : séparer les deux zones prédit mieux les poses qu'on n'a pas vues. Proche de zéro ou négatif : rien ne se
    reproduit d'une moitié à l'autre."""
    if len(i1) < POINTS_MINI or len(i2) < POINTS_MINI:
        return np.nan
    gains = []
    for ajust, juge in ((SA, SB), (SB, SA)):
        s1, s2 = sommes(ajust, i1), sommes(ajust, i2)
        u = tuple(a + b for a, b in zip(s1, s2))
        t1, t2 = sommes(juge, i1), sommes(juge, i2)
        tu = tuple(a + b for a, b in zip(t1, t2))
        separe = cout(t1, ajuster(s1)) + cout(t2, ajuster(s2))
        if separe <= 0:
            return np.nan
        gains.append((cout(tu, ajuster(u)) - separe) / separe)
    return float(np.mean(gains))


def espacement(p):
    return float(np.median(cKDTree(p).query(p, 2)[0][:, 1]))


def comparer(SA, SB, p, e, a, b, w, rng):
    """Gain de la séparation entre les matériaux a et b, et gains placebo. Renvoie (gain, placebos, genre)."""
    ia, ib = np.flatnonzero(e == a), np.flatnonzero(e == b)
    da = cKDTree(p[ib]).query(p[ia])[0]  # distance de chaque point de a au matériau b
    db = cKDTree(p[ia]).query(p[ib])[0]
    bande_a, bande_b = ia[da < w], ib[db < w]
    if len(bande_a) >= POINTS_MINI and len(bande_b) >= POINTS_MINI:
        vrai = gain(SA, SB, bande_a, bande_b)
        placebos = []
        for idx, dist in ((ia, da), (ib, db)):
            for k in DECALAGES:
                interieur = idx[(dist >= k * w) & (dist < (k + 1) * w)]
                exterieur = idx[(dist >= (k + 1) * w) & (dist < (k + 2) * w)]
                placebos.append(gain(SA, SB, interieur, exterieur))
        return vrai, placebos, "frontiere"
    vrai = gain(SA, SB, ia, ib)
    placebos = []
    for idx in (ia, ib):
        for _ in range(PLANS):
            normale = rng.normal(size=3)
            cote = (p[idx] - p[idx].mean(0)) @ normale > 0
            placebos.append(gain(SA, SB, idx[cote], idx[~cote]))
    return vrai, placebos, "zones"


def etiqueter(S, liste, gardes, d, graphe, lam):
    """Étiquetage d'E027 pour les candidats `gardes` : coupe de graphe, puis propagation depuis les ancres."""
    u = lobes.unaires(S, [liste[g] for g in gardes])
    if len(gardes) == 1:
        return np.zeros(len(u), int)
    e = aj.couper(u, graphe, lam)
    if lobes.PROPAGER:
        e, _ = lobes.propager(d["p"], d["n"], u, S["n"], e)
    return e


def segmenter(d, lam=lobes.LAM, alphas=lobes.ALPHAS):
    """E027, puis fusion des matériaux dont la séparation ne dépasse pas les frontières placebo de l'objet."""
    S = lobes.statistiques(d, alphas)
    liste, info = lobes.candidats(S, alphas)
    if len(liste) == 1:
        return {"etiquettes": np.zeros(len(d["p"]), int), "k": 1, "materiaux": [], "k_e027": 1, "fusions": [], **info}
    u = lobes.unaires(S, liste)
    gardes = lobes.choisir_par_ancres(u, S["n"])
    graphe = aj.graphe_voisins(d["p"], chaine.VOISINS, d["n"])
    poses = np.unique(d["pose"])
    paires = np.zeros(poses.max() + 1, bool)
    paires[poses[::2]] = True
    SA = lobes.statistiques(moitie(d, paires), alphas)
    SB = lobes.statistiques(moitie(d, ~paires), alphas)
    w = LARGEUR * espacement(d["p"])
    rng = np.random.default_rng(GRAINE)
    k_e027, fusions = len(gardes), []
    e = etiqueter(S, liste, gardes, d, graphe, lam)
    while len(gardes) > 1:
        presents = [m for m in range(len(gardes)) if (e == m).sum() >= POINTS_MINI]
        if len(presents) < len(gardes):  # un candidat sans points : on le retire sans test
            absent = next(m for m in range(len(gardes)) if m not in presents)
            fusions.append({"retire": gardes[absent], "raison": "sans points"})
            gardes.pop(absent)
            e = etiqueter(S, liste, gardes, d, graphe, lam)
            continue
        pire = None
        for a in range(len(gardes)):
            for b in range(a + 1, len(gardes)):
                vrai, placebos, genre = comparer(SA, SB, d["p"], e, a, b, w, rng)
                ref = np.nanmax(placebos) if np.isfinite(placebos).any() else 0.0
                ref = max(ref, 0.0)
                marge = (vrai / ref) if ref > 0 else (np.inf if vrai > 0 else 0.0)
                if not np.isfinite(vrai) or vrai <= 0:
                    marge = 0.0
                essai = {"a": gardes[a], "b": gardes[b], "genre": genre, "gain": None if not np.isfinite(vrai) else round(vrai, 5),
                         "placebo_max": round(float(ref), 5), "marge": None if not np.isfinite(marge) else round(float(marge), 3)}
                if marge < RAPPORT and (pire is None or marge < pire[0]):
                    pire = (marge, a, b, essai)
        if pire is None:
            break
        _, a, b, essai = pire
        retire = a if (e == a).sum() < (e == b).sum() else b
        essai["retire"] = gardes[retire]
        fusions.append(essai)
        gardes.pop(retire)
        e = etiqueter(S, liste, gardes, d, graphe, lam)
    e = np.unique(e, return_inverse=True)[1]
    materiaux = [{"alpha": None if liste[g][0] is None else round(float(alphas[liste[g][0]]), 4),
                  "amplitude": np.round(liste[g][1], 4).tolist()} for g in gardes]
    return {"etiquettes": e, "k": len(gardes), "materiaux": materiaux, "k_e027": k_e027, "fusions": fusions,
            "largeur_bande_mm": round(w, 3), **info}


# E031 : la même statistique, appliquée à une fusion de régions (Nock et Nielsen 2004), et non aux groupes d'E027.
#
# Diagnostic d'E030 (fiche E030) : sur la vraie partition, le gain dépasse largement les placebos (deux sphères :
# 1,15 contre 0,04, `moka_pot` : 0,061 contre 0,015). L'échec vient de la recherche : les groupes d'E027 chevauchent
# déjà les deux sphères, et retirer un candidat refait un étiquetage qui perd la vraie séparation. Ici, on part de
# petites régions découpées par la position seule, sans regarder les mesures. On fusionne d'abord les voisines les
# plus semblables. Une fusion est refusée si le gain de la séparation dépasse `RAPPORT` fois le plus fort placebo des
# deux groupes. Les placebos d'un groupe grandissent avec lui : une variation lente d'aspect sur un même matériau est
# absorbée au fil de la croissance, un saut de matière ne l'est pas.

POINTS_PAR_REGION = 60  # environ 100 régions à 6 000 points


def regions(p, n_par_region=POINTS_PAR_REGION, graine=GRAINE):
    """Petites régions par k-moyennes sur la position seule, et leurs voisinages (régions qui se touchent)."""
    from scipy.cluster.vq import kmeans2

    k = max(2, len(p) // n_par_region)
    _, r = kmeans2(p, k, minit="++", seed=graine)
    r = np.unique(r, return_inverse=True)[1]
    voisins = cKDTree(p).query(p, chaine.VOISINS + 1)[1][:, 1:]
    a, b = np.repeat(r, chaine.VOISINS), r[voisins.ravel()]
    bord = a != b
    paires = {(int(min(x, y)), int(max(x, y))) for x, y in zip(a[bord], b[bord])}
    return r, paires


def placebo_max(SA, SB, p, idx, rng, plans=PLANS):
    g = []
    for _ in range(plans):
        normale = rng.normal(size=3)
        cote = (p[idx] - p[idx].mean(0)) @ normale > 0
        g.append(gain(SA, SB, idx[cote], idx[~cote]))
    g = np.asarray(g, float)
    return max(float(np.nanmax(g)), 0.0) if np.isfinite(g).any() else 0.0


def segmenter_regions(d, lam=lobes.LAM, alphas=lobes.ALPHAS):
    """E031 : fusion de régions par la statistique d'E030, puis étiquetage d'E027 avec un lobe par groupe."""
    S = lobes.statistiques(d, alphas)
    poses = np.unique(d["pose"])
    paires_poses = np.zeros(poses.max() + 1, bool)
    paires_poses[poses[::2]] = True
    SA = lobes.statistiques(moitie(d, paires_poses), alphas)
    SB = lobes.statistiques(moitie(d, ~paires_poses), alphas)
    p = d["p"]
    rng = np.random.default_rng(GRAINE)
    r, voisines = regions(p)
    membres = {g: np.flatnonzero(r == g) for g in np.unique(r)}
    ref, cumuls = {}, {}

    def cumul(g):
        if g not in cumuls:
            cumuls[g] = (sommes(SA, membres[g]), sommes(SB, membres[g]))
        return cumuls[g]

    def reference(g):
        if g not in ref:
            ref[g] = placebo_max(SA, SB, p, membres[g], rng)
        return ref[g]

    def marge(a, b):
        if len(membres[a]) < POINTS_MINI or len(membres[b]) < POINTS_MINI:
            v = np.nan
        else:
            (a1, b1), (a2, b2) = cumul(a), cumul(b)
            v = gain_sommes(a1, b1, a2, b2)
        if not np.isfinite(v) or v <= 0:
            return 0.0, v
        m = max(reference(a), reference(b))
        return (v / m if m > 0 else np.inf), v

    journal = {"regions": len(membres), "fusions_voisines": 0, "fusions_lointaines": 0}
    suivant = max(membres) + 1
    # 1. Voisines, la plus semblable d'abord, tant que la marge reste sous RAPPORT.
    while True:
        meilleure = None
        for a, b in voisines:
            m, _ = marge(a, b)
            if m < RAPPORT and (meilleure is None or m < meilleure[0]):
                meilleure = (m, a, b)
        if meilleure is None:
            break
        _, a, b = meilleure
        membres[suivant] = np.concatenate([membres.pop(a), membres.pop(b)])
        voisines = {(min(x if x not in (a, b) else suivant, y if y not in (a, b) else suivant),
                     max(x if x not in (a, b) else suivant, y if y not in (a, b) else suivant))
                    for x, y in voisines if {x, y} != {a, b}}
        voisines = {q for q in voisines if q[0] != q[1]}
        journal["fusions_voisines"] += 1
        suivant += 1
    # 2. Toutes les paires restantes, voisines ou non (deux plages du même plastique séparées par du métal).
    while len(membres) > 1:
        cles = sorted(membres)
        meilleure = None
        for i, a in enumerate(cles):
            for b in cles[i + 1:]:
                m, _ = marge(a, b)
                if m < RAPPORT and (meilleure is None or m < meilleure[0]):
                    meilleure = (m, a, b)
        if meilleure is None:
            break
        _, a, b = meilleure
        membres[suivant] = np.concatenate([membres.pop(a), membres.pop(b)])
        journal["fusions_lointaines"] += 1
        suivant += 1
    # 3. Un lobe partagé par groupe, puis coupe de graphe et propagation d'E027 sur tous les points.
    groupes = sorted(membres, key=lambda g: -len(membres[g]))
    liste = []
    for g in groupes:
        j, A = ajuster(sommes(S, membres[g]))
        liste.append((None, np.zeros(3)) if not (A > 0).any() else (j, A))
    journal["tailles"] = [int(len(membres[g])) for g in groupes]
    if len(liste) == 1:
        e = np.zeros(len(p), int)
    else:
        graphe = aj.graphe_voisins(p, chaine.VOISINS, d["n"])
        u = lobes.unaires(S, liste)
        e = aj.couper(u, graphe, lam)
        if lobes.PROPAGER:
            e, _ = lobes.propager(p, d["n"], u, S["n"], e)
    e = np.unique(e, return_inverse=True)[1]
    materiaux = [{"alpha": None if j is None else round(float(alphas[j]), 4), "amplitude": np.round(A, 4).tolist()}
                 for j, A in liste]
    return {"etiquettes": e, "k": int(e.max() + 1), "materiaux": materiaux, **journal}
