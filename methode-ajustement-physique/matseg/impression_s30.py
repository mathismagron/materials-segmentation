"""E077a, essai exploratoire. Distinguer une impression d'une trame en relief de même période et de même orientation.

Plaque lambertienne d'E074 vue de dessus, LED directionnelles des deux dômes d'E074.
Le relief est une pente sinusoïdale, l'impression une modulation sinusoïdale de l'albédo.
Le modèle 3D donné à la mesure contient la courbure lente, jamais la trame.
"""
import argparse
import json
import pickle
from itertools import product
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
import scipy.fft as sfft
from scipy.ndimage import correlate1d, gaussian_filter

from matseg.ajustement import ari
from matseg.trame_affine import energie as energie_pentes
from matseg.trame_s29 import DOMES, dispositifs, fscore, pentes

SORTIE = Path("runs/E077a")
RHO = .4
LENTE = 24.            # période de la courbure lente, en mm
PHASE_RELIEF = .7      # phase du relief à x = 0, comme la réserve d'E074b
LAMBDAS = (1.2, 1.7, 2.4, 3.4)          # longueurs d'onde de Gabor, en mm
ORIENTATIONS = np.arange(4)*np.pi/4
BANDES = (.25, .45, .70, 1.0)           # bornes radiales de Fourier, en cycles par mm
FENETRE = 6.           # côté de la fenêtre de Fourier, en mm
NIVEAUX = 4            # niveaux d'ondelettes
SIGMA_FOND = 2.        # moyenne locale qui normalise les signaux, en mm
SIGMA_MESURE = 1.      # lissage des mesures, en mm

# Scènes : (impression à gauche, relief à gauche, impression à droite, relief à droite).
SCENES = {
    "lisse_unie": (0, 0, 0, 0),
    "lisse_imprimee": (1, 0, 1, 0),
    "relief_uni": (0, 1, 0, 1),
    "relief_imprime": (1, 1, 1, 1),
    "peinture_lisse": (0, 0, 1, 0),
    "peinture_relief": (0, 1, 1, 1),
    "relief_seul": (1, 0, 1, 1),
    "piege": (1, 0, 0, 1),
}
UNIFORMES = ("lisse_unie", "lisse_imprimee", "relief_uni", "relief_imprime")
GRAINES = {"developpement": (7701, 7702, 7703), "reserve": (7711, 7712, 7713)}
PERIODES = {"developpement": (2.,), "reserve": (1.6, 2.4)}


def grille(pas):
    u = np.arange(-24, 24, pas) + pas/2
    v = np.arange(-12, 12, pas) + pas/2
    return np.meshgrid(u, v)


def cible(u, scene):
    _, rg, _, rd = SCENES[scene]
    return np.where(u < 0, rg, rd).astype(int)


def rendu(c, d, *, bruit="complet", saturation=None, specul=0., recalage=False, erreur_normale=0.):
    """Images (h, w, L), normale du modèle 3D (h, w, 3) et albédo exact (h, w)."""
    pas, theta, P = c["pas"], np.radians(c["theta"]), c["periode"]
    u, v = grille(pas)
    o = pas*((np.arange(4)+.5)/4-.5)
    us = u[..., None, None] + o[None, None, :, None]
    vs = v[..., None, None] + o[None, None, None, :]
    us, vs = (a.reshape(*u.shape, 16) for a in np.broadcast_arrays(us, vs))
    ig, rg, idr, rd = SCENES[c["scene"]]
    gauche = us < 0
    imprime = np.where(gauche, ig, idr).astype(bool)
    relief = np.where(gauche, rg, rd).astype(bool)
    w = us*np.cos(theta) + vs*np.sin(theta)
    beta = np.tan(np.radians(c["courbure"]))
    lent = beta*np.sin(2*np.pi*us/LENTE)
    fin = relief*np.tan(np.radians(c["alpha"]))*np.cos(2*np.pi*w/P + PHASE_RELIEF)
    gx, gy = lent + fin*np.cos(theta), fin*np.sin(theta)
    n = np.stack((-gx, -gy, np.ones_like(gx)), -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    rho = RHO*(1 + imprime*c["contraste"]*np.cos(2*np.pi*w/P + PHASE_RELIEF + c["dephasage"]))
    nl = np.clip(np.einsum("hwsc,lc->hwsl", n, d, optimize=True), 0, None)
    m = rho[..., None]*nl/np.pi
    if specul:
        h = d + np.array([0, 0, 1.])
        h /= np.linalg.norm(h, axis=1, keepdims=True)
        nh = np.clip(np.einsum("hwsc,lc->hwsl", n, h, optimize=True), 0, None)
        m = m + specul*nh**80*nl
    m = m.mean(2)
    if bruit:
        rng = np.random.default_rng(c["graine"])
        additif = .00035 if bruit in ("complet", "additif") else 0.
        relatif = .007 if bruit in ("complet", "relatif") else 0.
        m = m + (additif + relatif*m)*rng.standard_normal(m.shape)
    if saturation is not None:
        m = np.minimum(m, saturation*np.percentile(m, 99))
    if recalage:
        m[..., 1::2] = np.concatenate((m[:, :1, 1::2], m[:, :-1, 1::2]), 1)
    pente = beta*np.sin(2*np.pi*u/LENTE)
    a = np.radians(erreur_normale)
    nm = np.stack((-pente*np.cos(a) + np.sin(a), np.zeros_like(u), np.cos(a) + pente*np.sin(a)), -1)
    nm /= np.linalg.norm(nm, axis=-1, keepdims=True)
    return m, nm, rho.mean(-1)


def signaux(m, nm, d, apprendre=None, appliquer=None):
    """Intensité normalisée, albédo estimé et résidu normalisé.

    Pour le contrôle croisé, l'albédo s'estime sur les LED `apprendre` et le résidu se
    mesure sur les LED `appliquer`. Sans indication, toutes les LED servent aux deux."""
    L = m.shape[-1]
    apprendre = np.arange(L) if apprendre is None else apprendre
    appliquer = np.arange(L) if appliquer is None else appliquer
    nl = np.clip(np.einsum("hwc,lc->hwl", nm, d, optimize=True), 0, None)/np.pi
    garde = nl[..., apprendre] > .15/np.pi
    rapport = np.where(garde, m[..., apprendre]/np.maximum(nl[..., apprendre], 1e-12), np.nan)
    albedo = np.nan_to_num(np.nanmedian(rapport, -1))
    return albedo, nl, appliquer


def fond(x, pas):
    s = SIGMA_FOND/pas
    return gaussian_filter(x, (s, s) + (0,)*(x.ndim-2), mode="reflect")


def preparer(m, nm, d, pas, apprendre=None, appliquer=None):
    albedo, nl, appliquer = signaux(m, nm, d, apprendre, appliquer)
    I = m[..., appliquer]
    f = np.maximum(fond(I, pas), 1e-9)
    intensite = I/f - 1
    residu = (I - albedo[..., None]*nl[..., appliquer])/f
    alb = albedo/np.maximum(fond(albedo, pas), 1e-9) - 1
    return dict(intensite=intensite, residu=residu, albedo_estime=alb[..., None])


def noyaux_gabor(forme, pas):
    """Transformées de Fourier des noyaux de Gabor complexes, normalisés pour qu'un cosinus
    d'amplitude 1 à la longueur d'onde du filtre donne une réponse de module 1."""
    h, w = forme
    noyaux = []
    for lam, o in product(LAMBDAS, ORIENTATIONS):
        if lam <= 2*pas:
            continue
        s = .56*lam/pas
        r = int(np.ceil(3*s))
        y, x = np.mgrid[-r:r+1, -r:r+1]
        g = np.exp(-(x*x + y*y)/(2*s*s))
        onde = np.exp(2j*np.pi*(x*np.cos(o) + y*np.sin(o))*pas/lam)
        k = g*onde
        k -= g*k.sum()/g.sum()
        k /= g.sum()/2
        plein = np.zeros((h, w), complex)
        plein[:2*r+1, :2*r+1] = k
        plein = np.roll(plein, (-r, -r), (0, 1))
        noyaux.append(np.fft.fft2(plein))
    return noyaux


def gabor(x, pas, cache):
    """Réponses complexes (canal, h, w, L) par convolution circulaire sur l'image miroir."""
    h, w, _ = x.shape
    miroir = np.concatenate((x, x[::-1]), 0)
    miroir = np.concatenate((miroir, miroir[:, ::-1]), 1)
    cle = (miroir.shape[:2], pas)
    if cle not in cache:
        cache[cle] = noyaux_gabor(miroir.shape[:2], pas)
    X = sfft.fft2(miroir, axes=(0, 1))
    return np.stack([sfft.ifft2(X*k[..., None], axes=(0, 1))[:h, :w] for k in cache[cle]])


def fourier(x, pas):
    """Énergies (canal, h, w, L) par bande radiale et secteur de direction."""
    n = int(round(FENETRE/pas))
    n += n % 2
    pas_c = max(1, int(round(.5/pas)))
    h, w, L = x.shape
    p = np.pad(x, ((n//2, n//2), (n//2, n//2), (0, 0)), mode="reflect")
    fen = np.outer(np.hanning(n), np.hanning(n))
    fx = np.fft.fftfreq(n, pas)
    FY, FX = np.meshgrid(fx, fx, indexing="ij")
    rayon = np.hypot(FX, FY)
    angle = np.mod(np.arctan2(FY, FX), np.pi)
    nyquist = 1/(2*pas)
    canaux = []
    for a, b in zip(BANDES[:-1], BANDES[1:]):
        if a >= nyquist:
            continue
        for k in range(4):
            sect = np.abs(np.mod(angle - k*np.pi/4 + np.pi/8, np.pi) - np.pi/8) < np.pi/8 + 1e-9
            canaux.append((rayon >= a) & (rayon < min(b, nyquist)) & sect)
    # Spectre réel : on garde la moitié des colonnes et on compte deux fois celles qui ont un symétrique.
    poids = np.full(n//2 + 1, 2.)
    poids[0] = poids[-1] = 1.
    M = np.stack([(c[:, :n//2 + 1]*poids).ravel() for c in canaux], 1).astype("f4")
    centres_y = np.arange(0, h, pas_c)
    centres_x = np.arange(0, w, pas_c)
    fenetres = sliding_window_view(p, (n, n), axis=(0, 1))[centres_y][:, centres_x]
    fenetres = (fenetres - fenetres.mean((-1, -2), keepdims=True)).astype("f4")
    F = np.abs(sfft.rfft2(fenetres*fen.astype("f4"), axes=(-2, -1)))**2/(fen**2).sum()
    e = (F.reshape(*F.shape[:3], -1) @ M).astype(float)
    e = np.repeat(np.repeat(e, pas_c, 0), pas_c, 1)[:h, :w]
    sortie = np.moveaxis(e, -1, 0)
    return sortie


def ondelettes(x):
    """Coefficients signés (canal, h, w, L) de Haar sans décimation."""
    a = x
    sortie = []
    for j in range(NIVEAUX):
        s = 2**j
        bas = np.zeros(s+1)
        bas[0] = bas[-1] = .5
        haut = np.zeros(s+1)
        haut[0], haut[-1] = .5, -.5

        def filtre(z, k0, k1):
            return correlate1d(correlate1d(z, k0, axis=0, mode="reflect"), k1, axis=1, mode="reflect")
        sortie += [filtre(a, bas, haut), filtre(a, haut, bas), filtre(a, haut, haut)]
        a = filtre(a, bas, bas)
    return np.stack(sortie)


def lisser(e, pas):
    s = SIGMA_MESURE/pas
    return gaussian_filter(e, (0, s, s), mode="reflect")


def mesures(sig, pas, cache):
    """Toutes les mesures d'une acquisition, chacune une carte (h, w) positive."""
    r = {}
    for nom, x in sig.items():
        led = x.shape[-1] > 1
        C = gabor(x, pas, cache)
        e = np.abs(C)**2
        r[f"gabor_{nom}_energie"] = lisser(e.mean(-1), pas).max(0)
        if led:
            r[f"gabor_c_{nom}_variation"] = lisser((np.abs(C - C.mean(-1, keepdims=True))**2).mean(-1), pas).max(0)
            r[f"gabor_e_{nom}_variation"] = lisser(e.std(-1), pas).max(0)
        F = fourier(x, pas)
        r[f"fourier_{nom}_energie"] = lisser(F.mean(-1), pas).max(0)
        if led:
            r[f"fourier_{nom}_variation"] = lisser(F.std(-1), pas).max(0)
        W = ondelettes(x)
        r[f"ondelettes_{nom}_energie"] = lisser((W**2).mean(-1), pas).max(0)
        if led:
            r[f"ondelettes_{nom}_variation"] = lisser(W.var(-1), pas).max(0)
    return r


def toutes_mesures(m, nm, d, pas, cache, albedo_exact=None):
    r = mesures(preparer(m, nm, d, pas), pas, cache)
    a, b = pentes(m, d)
    r["pentes_e074b"] = np.maximum(energie_pentes(a, b, round(1./pas))[1], 0)
    if albedo_exact is not None:
        x = (albedo_exact/np.maximum(fond(albedo_exact, pas), 1e-9) - 1)[..., None]
        for k, v in mesures({"albedo_exact": x}, pas, cache).items():
            r[k] = v
    return r


def configurations(lot):
    base = list(product(DOMES, (.25, .50), (0., 5.), GRAINES[lot]))
    for P, scene in product(PERIODES[lot], SCENES):
        ig, rg, idr, rd = SCENES[scene]
        imprime, relief = ig or idr, rg or rd
        if scene == "lisse_unie" and P != PERIODES[lot][0]:
            continue
        for theta, alpha, contraste, dephasage in product(
                (0., 30.) if imprime or relief else (0.,),
                (3.5, 7.) if relief else (3.5,),
                (.3, .8) if imprime else (0.,),
                (0., np.pi/2, np.pi) if imprime and relief else (0.,)):
            for dome, pas, courbure, graine in base:
                yield dict(lot=lot, scene=scene, periode=P, theta=theta, alpha=alpha, contraste=contraste,
                           dephasage=round(float(dephasage), 4), dome=dome, pas=pas, courbure=courbure,
                           graine=graine)


def cle(c):
    return "_".join(str(c[k]) for k in ("scene", "periode", "theta", "alpha", "contraste", "dephasage",
                                        "dome", "pas", "courbure", "graine"))


ECHANTILLON = 3   # un pixel sur trois dans chaque direction pour les AUC


def traiter(c):
    d = dispositifs(c["dome"])
    m, nm, rho = rendu(c, d)
    r = toutes_mesures(m, nm, d, c["pas"], {}, rho)
    u = grille(c["pas"])[0]
    y = cible(u, c["scene"])
    s = np.s_[::ECHANTILLON, ::ECHANTILLON]
    return cle(c), c, y[s].astype("u1"), {k: np.log(v[s] + 1e-12).astype("f4") for k, v in r.items()}, \
        {k: np.log(v + 1e-12).astype("f4") for k, v in r.items()}, y


def auc(pos, neg):
    """Aire sous la courbe ROC par les rangs, ex aequo comptés pour moitié."""
    x = np.concatenate((pos, neg))
    ordre = np.argsort(x, kind="mergesort")
    rang = np.empty(len(x))
    rang[ordre] = np.arange(1, len(x)+1)
    _, inv, nb = np.unique(x, return_inverse=True, return_counts=True)
    somme = np.bincount(inv, rang)
    rang = (somme/nb)[inv]
    return float((rang[:len(pos)].sum() - len(pos)*(len(pos)+1)/2)/(len(pos)*len(neg)))


def seuil_equilibre(pos, neg):
    """Seuil qui maximise l'exactitude équilibrée, au milieu de deux valeurs consécutives."""
    x = np.concatenate((pos, neg))
    y = np.concatenate((np.ones(len(pos)), np.zeros(len(neg))))
    o = np.argsort(x)
    x, y = x[o], y[o]
    vp = len(pos) - np.cumsum(y)          # positifs au-dessus du seuil placé après i
    vn = np.cumsum(1-y)
    exact = .5*(vp/len(pos) + vn/len(neg))
    i = int(np.argmax(exact))
    return float((x[i] + x[min(i+1, len(x)-1)])/2), float(exact[i])


def decision(carte, seuil):
    return (carte > seuil).astype(int)


def noter_scene(y, z, pas):
    k = len(np.unique(z))
    k_vrai = len(np.unique(y))
    r = dict(k=k, part_relief=round(float(z.mean()), 4))
    if k_vrai == 1:
        r["reussi"] = k == 1
    else:
        r["ari"] = round(ari(y.ravel(), z.ravel()), 4)
        r["frontiere"] = round(fscore(y, z, pas), 4)
        r["reussi"] = k == 2 and r["ari"] >= .9 and r["frontiere"] >= .9
    return r


def seuils(processus=4):
    """Seuils fixés sur les scènes uniformes du développement, puis AUC du développement."""
    cas = [c for c in configurations("developpement") if c["scene"] in UNIFORMES]
    pos, neg = {}, {}
    with Pool(processus) as pool:
        for _, c, y, ech, _, _ in pool.imap_unordered(traiter, cas, chunksize=4):
            for k, v in ech.items():
                pos.setdefault(k, []).append(v[y == 1])
                neg.setdefault(k, []).append(v[y == 0])
    res = {}
    for k in sorted(pos):
        p, n = np.concatenate(pos[k]), np.concatenate(neg[k])
        s, e = seuil_equilibre(p, n)
        res[k] = dict(seuil=s, exactitude_equilibree=round(e, 4), auc=round(auc(p, n), 4))
    SORTIE.mkdir(parents=True, exist_ok=True)
    (SORTIE/"seuils.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    return res


def evaluer(lot, processus=4):
    """Décisions de toutes les scènes d'un lot avec les seuils du développement."""
    regle = json.loads((SORTIE/"seuils.json").read_text(encoding="utf-8"))
    lignes = []
    pos, neg = {}, {}
    piege = {}
    with Pool(processus) as pool:
        for nom, c, y, ech, cartes, yplein in pool.imap_unordered(traiter, list(configurations(lot)), chunksize=4):
            ligne = dict(c)
            for k, carte in cartes.items():
                ligne[k] = noter_scene(yplein, decision(carte, regle[k]["seuil"]), c["pas"])
            lignes.append(ligne)
            if c["scene"] in UNIFORMES:
                for k, v in ech.items():
                    pos.setdefault((c["periode"], k), []).append(v[y == 1])
                    neg.setdefault((c["periode"], k), []).append(v[y == 0])
            if c["scene"] in ("lisse_imprimee", "relief_uni"):
                for k, v in ech.items():
                    piege.setdefault((c["periode"], k, c["scene"]), []).append(v.ravel())
    SORTIE.mkdir(parents=True, exist_ok=True)
    with open(SORTIE/f"{lot}_brut.pkl", "wb") as f:
        pickle.dump(dict(lignes=lignes, pos=pos, neg=neg, piege=piege), f)
    aucs = {}
    for (P, k) in pos:
        p, n = np.concatenate(pos[(P, k)]), np.concatenate(neg[(P, k)])
        a_piege = auc(np.concatenate(piege[(P, k, "relief_uni")]), np.concatenate(piege[(P, k, "lisse_imprimee")])) \
            if (P, k, "relief_uni") in piege and (P, k, "lisse_imprimee") in piege else float("nan")
        aucs.setdefault(k, {})[str(P)] = dict(auc=round(auc(p, n), 4), auc_imprime_contre_relief=round(a_piege, 4))
    (SORTIE/f"{lot}.json").write_text(json.dumps(dict(auc=aucs, cas=lignes), indent=1), encoding="utf-8")


DEFAUTS = {
    "aucun": {},
    "additif_seul": dict(bruit="additif"),
    "relatif_seul": dict(bruit="relatif"),
    "sans_bruit": dict(bruit=None),
    "saturation": dict(saturation=.8),
    "normale_1.5": dict(erreur_normale=1.5),
    "speculaire": dict(specul=.3),
    "recalage": dict(recalage=True),
    "tous": dict(saturation=.8, erreur_normale=1.5, specul=.3, recalage=True),
}


def faux_reliefs():
    regle = json.loads((SORTIE/"seuils.json").read_text(encoding="utf-8"))
    res = {}
    cache = {}
    for defaut, opts in DEFAUTS.items():
        for scene in ("piege", "peinture_lisse", "lisse_imprimee", "relief_uni"):
            for graine in (7721, 7722, 7723):
                c = dict(scene=scene, periode=2., theta=0., alpha=3.5,
                         contraste=.8 if scene != "relief_uni" else 0.,
                         dephasage=round(np.pi/2, 4), dome="serre", pas=.25, courbure=0., graine=graine)
                d = dispositifs("serre")
                m, nm, rho = rendu(c, d, **opts)
                r = toutes_mesures(m, nm, d, .25, cache)
                y = cible(grille(.25)[0], scene)
                for k, v in r.items():
                    z = decision(np.log(v + 1e-12), regle[k]["seuil"])
                    res.setdefault(defaut, {}).setdefault(scene, {}).setdefault(k, []).append(
                        noter_scene(y, z, .25))
    (SORTIE/"faux_reliefs.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


def repetabilite():
    """Mesures sur deux moitiés de LED, alternées ou par secteur d'azimut."""
    res = {}
    cache = {}
    for scene, theta, dome in product(("lisse_imprimee", "relief_uni", "relief_imprime"), (0., 30.), DOMES):
        c = dict(scene=scene, periode=2., theta=theta, alpha=3.5,
                 contraste=.8 if "imprim" in scene else 0., dephasage=round(np.pi/2, 4),
                 dome=dome, pas=.25, courbure=5., graine=7701)
        d = dispositifs(dome)
        m, nm, _ = rendu(c, d)
        az = np.arctan2(d[:, 1], d[:, 0])
        partages = {"alterne": (np.arange(0, 30, 2), np.arange(1, 30, 2)),
                    "secteurs": (np.nonzero(np.cos(az) >= 0)[0], np.nonzero(np.cos(az) < 0)[0])}
        for nom, (A, B) in partages.items():
            cartes = []
            for apprendre, appliquer in ((B, A), (A, B)):
                sig = preparer(m, nm, d, .25, apprendre, appliquer)
                cartes.append(mesures(sig, .25, cache))
            for k in cartes[0]:
                if "variation" not in k:
                    continue
                a, b = (np.log(x[k] + 1e-12).ravel() for x in cartes)
                res.setdefault(k, {})[f"{scene}_{theta}_{dome}_{nom}"] = dict(
                    correlation=round(float(np.corrcoef(a, b)[0, 1]), 4),
                    medianes=[round(float(np.median(a)), 3), round(float(np.median(b)), 3)])
    (SORTIE/"repetabilite.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("seuils", "developpement", "reserve", "faux_reliefs", "repetabilite"))
    ap.add_argument("--processus", type=int, default=4)
    a = ap.parse_args()
    if a.action == "seuils":
        seuils(a.processus)
    elif a.action in ("developpement", "reserve"):
        evaluer(a.action, a.processus)
    elif a.action == "faux_reliefs":
        faux_reliefs()
    else:
        repetabilite()
