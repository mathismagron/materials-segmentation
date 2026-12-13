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
