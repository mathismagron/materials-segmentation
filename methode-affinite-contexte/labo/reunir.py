"""E151 : réunir les pièces de `labo.pieces3d` en matières. Un niveau de cote, puis l'épreuve du décor.

    python -m labo.reunir faire <dossier de pièces> <reglages.json> <sortie> --essai "t13+M1+N115+q~" --tetes q=<avis>+<avis> [--niveaux -1,-0.6,-0.3,0] [--contact 0.25] [--trame <labo.trame decrire>:0.5] [--sans_decor] [--sans_verite]
    python -m labo.reunir noter <sortie> [--officielle]
    python -m labo.reunir essayer <dossier de pièces> <reglages.json> <sortie> --essai "t13+M1+N115+q~" --tetes q=<avis>+<avis> [--trame <labo.trame decrire>]

1. Deux groupes de pièces se réunissent tant que leur cote moyenne, plus le niveau, est positive. La cote est celle de la chaîne entre 3 000 points de surface : n'importe quelle liste d'avis, avec les poids de `labo.reel.moyenner`.
2. L'épreuve du décor : l'avis visuel prend souvent une autre teinte pour une autre matière. Deux groupes qui brillent, de teintes franchement différentes, au même reflet à géométrie égale, sont la même matière (P1).
   À teinte égale l'épreuve ne s'applique pas : une cote basse ne peut pas venir d'un décor. Deux groupes mats non plus, leur reflet ne dit rien.
   Un décor est peint sur son support : le plus petit des deux groupes doit toucher l'autre sur une bonne part de son tour. Sinon, il faut qu'un réseau physique, qui ne lit pas la couleur, dise oui.
3. Le contact, sur demande : un morceau entouré par l'autre groupe est plus souvent la même matière qu'une pièce posée ailleurs. La cote de deux groupes monte de `--contact` fois la part du contour du plus petit qui touche l'autre.
4. La trame, sur demande (E152) : entre deux pièces mates, la cote de `labo.trame` s'ajoute à celle de la chaîne. Le reflet compare ce qui brille, la trame ce qui ne brille pas.
5. L'épreuve recommence tant qu'elle réunit, le couple au reflet le plus proche d'abord. Aucune vérité n'est lue pour réunir.

`faire` écrit une carte par niveau dans `<sortie>/<essai>@<niveau>/<objet>/3d`, au format de `labo.surface`. Avec `<sortie>` = `~/s/cartes/<nom>`, `labo.reel.frontieres` et `labo.reel.pixels` la lisent sous le nom `<nom>:<essai>@<niveau>`.
`noter` donne l'ARI sur les 3 000 points, comme `labo.pieces3d noter`, la part de surface détachée à tort des objets d'une seule matière, et refait la réunion avec deux autres tirages d'atomes. `--officielle` : la note de surface de `labo.reel.pile`.
`essayer` juge une liste d'avis : niveau, contact et seuil choisis sur les autres objets, pour trois tirages, à côté de la même règle sans contact et de la chaîne seule. Avec `--trame`, son poids se choisit aussi, et les autres versions restent sans elle.
Un second tableau note les objets d'une seule matière par la part restée entière : leur ARI saute de 1 à 0 pour un seul point détaché, et ce saut décide du réglage à la place des autres objets. Une sortie par liste d'avis : les mesures y sont gardées sous le nom de l'essai.

Une nouvelle tête P1, pièces refaites avec elle :

    python -m labo.reel.moyenner <reglages.json> --tetes q=<avis>+<avis>+avis/P1 --reseaux t13 M1 N115 --essais "t13+M1+N115+q~"
    python -m labo.pieces3d preparer <dossier> --tetes q=<avis>+<avis>+avis/P1 --reseaux t13=<z> M1=<z> --photos <photos> --masques <masques>
    python -m labo.pieces3d apprendre <dossier> <dossier>/regles.json
    python -m labo.reunir essayer <dossier> <reglages.json> <sortie> --essai "t13+M1+N115+q~" --tetes q=<avis>+<avis>+avis/P1
"""

import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import torch
from scipy.spatial import cKDTree

from affinite_contexte.descripteurs import TRANCHES
from labo import pic as miroirs
from labo.reel.avis import DEV2, S
from labo.reel.empiler import HORS_REGLE
from labo.reflets import COUVERTURE, INCLINAISON, PROFIL, TEINTE

B = len(TRANCHES)
NIVEAU, SEUIL = -0.3, 0.25                 # choisis par dix-huit tours sur dix-neuf (E151)
BRILLANT, FRANCHE, COTE_MIN, MEME_TEINTE = 1.2, 0.4, -2.0, 0.25  # force du reflet, écart de teinte, cote la plus basse, écart entre teintes de reflet
SERRE = 0.10  # E198 : sous `COTE_MIN`, l'épreuve se tente encore, mais le reflet doit être le même à si peu près. À 0,25, une matière brillante sur quatre passe pour une autre, à 0,10 trois sur cent
TOUCHE, OUI = 0.4, 0.0  # part du tour du plus petit groupe qu'un décor partage avec son support, et cote d'un réseau physique qui en dispense. Entre 0,21 et 0,60 de contact, et entre -0,4 et +0,7 de cote, les réunions sont les mêmes sur nos dix-neuf objets
NIVEAUX, CONTACTS, SEUILS = np.round(np.arange(-1.2, 0.01, 0.1), 2), (0, 0.25, 0.5, 0.75, 1, 1.5), (0, 0.15, 0.2, 0.25, 0.3, 0.35)  # la grille d'`essayer`, contact et seuil 0 : la chaîne seule
POIDS_TRAME, PRESQUE = (0, 0.25, 0.5, 1), 0.005  # à si peu près, le poids de la trame le plus fort : les autres objets n'opposent presque jamais deux tissus
VERSIONS = {"chaîne": np.s_[:, :1, :1, 0], "règle": np.s_[:, :1, :, 0], "contact": np.s_[:, :, :, 0], "trame": np.s_[:]}  # les parts de la grille où chaque version choisit
TIRAGES = (0, 1, 2)
MIROIR = 0.3  # lampes par cellule près du miroir à partir desquelles une pièce sans reflet est dite mate (E161)
SEULES = ("plate", "d01_masque", "d02_theiere")  # une seule matière : tout ce qui se détache est une erreur
CELLULES, SUR, FORCE, REFLET, FORME = 0, slice(1, 1 + B), slice(1 + B, 1 + 2 * B), slice(1 + 2 * B, 4 + 2 * B), slice(4 + 2 * B, 6 + 2 * B)  # colonnes des atomes
PIC, COMPARE, VU = slice(1, 6), slice(1, 8), slice(2, 7)  # tranches d'angle où se lit la force du reflet, où deux reflets se comparent, où un atome doit être vu


# ------------------------------------------------------------------------------------------------ réunir


def par_la_cote(T, n, niveau, bord=None, contact=0, vetos=(), ecart=0.0, aide=0.0, chance=0.0):
    """Groupe de chaque pièce. Les groupes se réunissent tant que leur cote moyenne, plus le niveau, est positive, les plus proches d'abord. `T` : somme des cotes entre pièces, `n` : points de chaque pièce. Une pièce sans point reste seule.

    `bord` : longueur de frontière entre pièces. `contact` : ce que gagne la cote d'un groupe tout entouré par l'autre. `vetos` : [(valeur de chaque pièce, ce qui résume un groupe, ce qui oppose deux résumés)], deux groupes qu'un veto oppose ne se réunissent jamais (`labo.pic`, `labo.pbr_lampes`).
    `ecart` (E270) : à 0,5, la cote entre deux groupes se compte à partir de la moyenne de leurs cotes internes. C'est alors l'opposé du carré de la distance de leurs moyennes : une matière dispersée ne recule plus, et le niveau ne dépend plus
    de l'objet. `aide` : ce que gagne un petit groupe, dont la cote est moins sûre, par facteur e de sa part de l'objet et par cinquième.
    `chance` (E271) : poids de la chance a priori que deux points de l'objet soient de la même matière, la somme des carrés des parts des groupes une fois la réunion faite. Forte si l'objet n'a qu'une matière, faible s'il en a quatorze :
    nos réseaux ont appris à chances égales, c'est donc à la réunion d'en tenir compte."""
    g, T, n = np.arange(len(n)), T.copy(), n.astype(float)
    lus = [{k: resume(X[g == k]) for k in range(len(n))} for X, resume, _ in vetos]
    F = bord.copy() if contact else np.zeros_like(T)
    tour = F.sum(1)

    def cotes(a):
        petit = np.where(n < n[a], tour, tour[a])
        ok = (n > 0) & (n[a] > 0) & (np.arange(len(n)) != a)
        for L, (_, _, contraires) in zip(lus, vetos):
            if L[a] is not None:
                ok &= [not contraires(L[a], L[b]) for b in range(len(n))]
        return np.where(ok, T[a] / np.maximum(n[a] * n, 1e-12) + contact * F[a] / np.maximum(petit, 1e-9), -np.inf)

    if ecart or aide:
        brute, total = cotes, n.sum()

        def cotes(a):
            soi = np.diag(T) / np.maximum(n * n, 1e-12)
            return brute(a) - ecart * (soi + soi[a]) + 0.2 * aide * np.log(np.maximum(total / np.maximum(np.minimum(n, n[a]), 1e-9), 1))

    R = np.stack([cotes(a) for a in range(len(n))])
    while True:
        a, b = sorted(divmod(int(R.argmax()), len(n)))
        if chance:
            part = n / n.sum()
            p = min(0.999, max(0.001, float((part**2).sum() + 2 * part[a] * part[b])))
            if R[a, b] + niveau + chance * np.log(p / (1 - p)) <= 0:
                return g
        elif R[a, b] + niveau <= 0:
            return g
        tour[a] += tour[b] - 2 * F[a, b]
        for X in (T, F):
            X[a] += X[b]
            X[:, a] += X[:, b]
        F[a, a], F[b], F[:, b] = 0, 0, 0
        n[a], n[b] = n[a] + n[b], 0
        g[g == b] = a
        for L, (X, resume, _) in zip(lus, vetos):
            L[a], L[b] = resume(X[g == a]), None
        R[b], R[:, b] = -np.inf, -np.inf
        R[a] = R[:, a] = cotes(a)


def niveau_relatif(M, part=0.35, etendue=10.0, bas=0.25):
    """Le niveau de réunion propre à un objet, sans vérité et sans savoir de quel appareil ni de quel rendu il vient (E239).

    Sur de vraies photos tout se ressemble plus que sur nos scènes : le zéro des avis s'y déplace d'environ trois (E237, E238). Mais leur étendue le dit. `soi` : la cote médiane d'une pièce avec elle-même.
    `bas` : ce quantile des cotes entre deux pièces. Deux groupes se réunissent si leur cote dépasse `soi` moins `part` fois l'étendue, prise au moins égale à `etendue` : un objet d'une seule matière a une étendue petite, il ne doit pas se couper."""
    ok = M["n"] > 0
    n, T = M["n"][ok].astype(float), np.asarray(M["T"], float)[np.ix_(ok, ok)]
    poids = n[:, None] * n
    Q, i = T / poids, np.triu_indices(len(n), 1)

    def quantile(x, w, q):
        o = np.argsort(x)
        return float(x[o][np.searchsorted(np.cumsum(w[o]) / w.sum(), q)])

    soi = quantile(np.diag(Q), n, 0.5)
    return -(soi - part * max(soi - (quantile(Q[i], poids[i], bas) if len(n) > 1 else soi), etendue))


def lire_niveau(t):
    """Un nombre, ou `rel_<part>_<étendue>_<quantile>` : `niveau_relatif`."""
    if t.startswith("ec"):  # `ec_<seuil>_<aide>` : réunir selon l'écart entre groupes (E270)
        return ("ec", *(float(x) for x in t.split("_")[1:]))
    if t.startswith("ap"):  # `ap_<seuil>_<poids>` : l'écart entre groupes, et la chance a priori (E271)
        return ("ap", *(float(x) for x in t.split("_")[1:]))
    return tuple(float(x) for x in t.split("_")[1:]) if t.startswith("rel") else float(t)


def dire_niveau(x):
    if isinstance(x, tuple) and x[0] in ("ec", "ap"):
        return f"{x[0]}_" + "_".join(f"{y:g}" for y in x[1:])
    return "rel_" + "_".join(f"{y:g}" for y in x) if isinstance(x, tuple) else f"{x:g}"


def candidats(M, g, plancher=COTE_MIN):
    """Couples de groupes à éprouver : tous deux brillants, de teintes franchement différentes, au reflet de même teinte, que la cote n'exclut pas, et dont l'un peut être le support de l'autre : ils se touchent, ou un réseau physique dit oui."""
    k = np.unique(g[M["n"] > 0])
    u = (g[:, None] == k).astype(float)
    n, A = u.T @ M["n"], u.T @ M["sommes"]
    ecart = lambda x: np.linalg.norm(x[:, None] - x[None], axis=-1)
    pic = (A[:, FORCE] / np.maximum(A[:, SUR], 1e-9))[:, PIC].max(1)
    teinte = ecart((u.T @ M["couleur"])[:, :3] / (u.T @ M["noeuds"])[:, None])
    paires = lambda X: u.T @ X @ u
    contact = paires(M["bord"])
    tour = contact.sum(1) - np.diag(contact)  # sans la frontière entre pièces d'un même groupe
    oui = np.max([paires(X) / (n[:, None] * n) for X in M["reseaux"]], 0, initial=-np.inf)
    support = (contact / np.maximum(np.minimum(tour[:, None], tour), 1e-9) >= TOUCHE) | (oui > OUI)
    ok = support & (np.minimum(pic[:, None], pic) >= BRILLANT) & (teinte >= FRANCHE) & (ecart(A[:, REFLET] / np.maximum(A[:, CELLULES], 1)[:, None]) <= MEME_TEINTE) & (paires(M["T"]) / (n[:, None] * n) > plancher)
    lus = [([resume(X[g == x]) for x in k], contraires) for X, resume, contraires in M.get("vetos", ())]
    return [(k[a], k[b]) for a, b in zip(*np.nonzero(np.triu(ok, 1))) if not any(contraires(L[a], L[b]) for L, contraires in lus)]


def ecart_de_reflet(M, a, b, graine=0, combien=600, voisins=5):
    """Écart entre les reflets des pièces `a` et `b` (masques), à géométrie égale : chaque atome se compare aux atomes de l'autre groupe de mêmes inclinaison, courbure et couverture d'angles.

    Le relief de l'objet et la place des lampes changent la mesure du reflet autant qu'une autre matière. NaN si trop peu d'atomes se répondent."""
    A = M["atomes"]
    vu = A[:, SUR][:, VU].sum(1)
    f = np.c_[np.log1p(vu), (A[:, FORME] / np.maximum(A[:, CELLULES], 1)[:, None]) * (4, 3)]
    w, p = np.minimum(A[:, SUR][:, COMPARE], 20), A[:, FORCE][:, COMPARE] / np.maximum(A[:, SUR][:, COMPARE], 1e-6)
    I, J = (np.flatnonzero(x[M["piece"]] & (vu > 40)) for x in (a, b))
    if min(len(I), len(J)) < 12:
        return np.nan
    h, r = np.random.default_rng(graine), []
    for I, J in ((I, J), (J, I)):
        I = h.choice(I, min(combien, len(I)), False)
        d, j = cKDTree(f[J]).query(f[I], k=voisins)
        ici = d[:, -1] < 1
        if ici.sum() >= 8:
            I, j = I[ici], J[j[ici]]
            q = np.minimum(w[I][:, None], w[j])
            t = q.sum((0, 1))
            r.append(np.sqrt(((q * (p[j] - p[I][:, None])).sum((0, 1)) ** 2 / np.maximum(t, 1e-6)).sum() / t.sum()))
    return float(np.mean(r)) if r else np.nan


def avec_trame(M, dossier, poids, tetes=None, miroir=False, mates=0):
    """Le même objet, où la cote de `labo.trame` s'ajoute à celle de la chaîne entre pièces mates, pesée par sa sûreté. `tetes` : numéros des têtes à lire.

    `mates` : preuve de plus demandée entre deux pièces mates (E171). Ce qui brille brouille les avis, donc une même matière y obtient une cote plus basse, et le zéro commun est réglé pour elle. Entre deux pièces mates, il est trop bas."""
    if not poids:
        return M
    from labo import trame

    L = [trame.cote_des_pieces(Path(d) / f"{M['objet']}.npz", tetes) for d in str(dossier).split("+")]  # plusieurs lectures (E182) : chacune pèse sa sûreté
    assert all(p == trame.empreinte(M["l"]) for _, _, p in L), f"{M['objet']} : la trame a été lue sur d'autres pièces"
    sure = np.max([s for _, s, _ in L], 0)
    c = sum(c.clip(*trame.BORNES) * s for c, s, _ in L) / np.maximum(sum(s for _, s, _ in L), 1e-9)
    mate = (M["sommes"][:, FORCE] / np.maximum(M["sommes"][:, SUR], 1e-9))[:, PIC].max(1) < BRILLANT
    if miroir:  # E161 : une pièce jamais vue près du miroir n'est pas mate, on n'en sait rien, et la trame se tait
        mate &= M["sommes"][:, SUR][:, PIC].sum(1) >= MIROIR * M["sommes"][:, CELLULES]
    plus = c.clip(*trame.BORNES) * sure * (mate[:, None] & mate) * ~np.eye(len(c), dtype=bool)
    return {**M, "T": M["T"] + (poids * plus - mates * (mate[:, None] & mate) * ~np.eye(len(c), dtype=bool)) * M["n"][:, None] * M["n"]}


def avec_plus(M, dossier, poids):
    """Le même objet, où une mesure au pixel s'ajoute à la cote entre toutes ses pièces, mates ou non, bornée comme la trame : elle ne sait que séparer (`labo.translucide`, E185)."""
    if not poids:
        return M
    from labo import trame

    f = Path(dossier) / f"{M['objet']}.npz"
    c, sure, p = trame.cote_des_pieces(f)
    assert p == trame.empreinte(M["l"]), f"{M['objet']} : la mesure a été lue sur d'autres pièces"
    with np.load(f) as z:  # `labo.miroir` peut aussi réunir : ses bornes sont écrites avec lui
        bornes = tuple(z["bornes"]) if "bornes" in z else trame.BORNES
    return {**M, "T": M["T"] + poids * c.clip(*bornes) * sure * ~np.eye(len(c), dtype=bool) * M["n"][:, None] * M["n"]}


def avec_serre(M, serre):
    """Le même objet, où l'épreuve du décor se tente aussi entre deux groupes que la cote sépare franchement, si leurs reflets sont les mêmes à `serre` près (E198). 0 : la règle d'avant."""
    return {**M, "serre": serre} if serre else M


def avec_pic(M, dossier):
    """Le même objet, où deux groupes aux reflets de couleurs incompatibles ne se réunissent plus (E201)."""
    if not dossier:
        return M
    from labo import trame

    with np.load(Path(dossier) / f"{M['objet']}.npz") as z:
        assert str(z["pieces"]) == trame.empreinte(M["l"]), f"{M['objet']} : les reflets ont été lus sur d'autres pièces"
        force = (M["sommes"][:, FORCE] / np.maximum(M["sommes"][:, SUR], 1e-9))[:, PIC].max(1)
        return {**M, "vetos": [*M.get("vetos", ()), (np.where(force[:, None] >= miroirs.METAL, z["teintes"], np.nan), miroirs.resume, miroirs.deux_matieres)]}


def avec_lisse(M, dossier):
    """Le même objet, où deux groupes non métalliques de rugosités franchement différentes ne se réunissent plus (E205)."""
    if not dossier:
        return M
    from labo import pbr_lampes as pbr
    from labo import trame

    with np.load(Path(dossier) / f"{M['objet']}.npz") as z:
        assert str(z["pieces"]) == trame.empreinte(M["l"]), f"{M['objet']} : la rugosité a été lue sur d'autres pièces"
        r = np.full((len(M["n"]), 1), np.nan)
        r[z["z"][:, 0].astype(int), 0] = z["z"][:, 1]
    force = (M["sommes"][:, FORCE] / np.maximum(M["sommes"][:, SUR], 1e-9))[:, PIC].max(1)
    return {**M, "vetos": [*M.get("vetos", ()), (np.where(force[:, None] < miroirs.METAL, r, np.nan), pbr.resume, pbr.deux_matieres)]}


def avec_doute(M, part, force=BRILLANT):
    """Le même objet, où le réseau physique ne pèse plus que `part` quand l'une des deux pièces brille, le reste allant à l'avis visuel (E251). À appeler avant `avec_trame`. Un seul réseau, de même poids que l'avis visuel.

    Sur de vraies photos D1 lit mal les surfaces brillantes : il coupe l'aluminium d'une cafetière et confond bronze et marbre. Sur nos scènes il les lit bien."""
    if part == 1:
        return M
    assert len(M["reseaux"]) == 1, "le doute porte sur un seul réseau physique"
    pic = (M["sommes"][:, FORCE] / np.maximum(M["sommes"][:, SUR], 1e-9))[:, PIC].max(1)
    brille = (pic[:, None] >= force) | (pic >= force)
    D = np.asarray(M["reseaux"][0], float)
    return {**M, "T": M["T"] + (1 - part) * brille * (M["T"] - 2 * D)}


def avec_identique(M, teinte, reflet):
    """Le même objet, où deux groupes que les avis disent pareils (cote positive, sans niveau), de même teinte et de même reflet à géométrie égale, se réunissent quel que soit le niveau (E248). C'est P1 prise à la lettre.

    Le niveau relatif demande plus de preuves quand l'objet n'a que des avis voisins. Il coupait ainsi des matières que rien ne distingue : ni les avis, ni la couleur, ni le reflet."""
    return {**M, "identique": (teinte, reflet)} if teinte and reflet else M


def jumeaux(M, g):
    """Couples de groupes de cote positive et de même teinte, à comparer par leur reflet (`avec_identique`)."""
    k = np.unique(g[M["n"] > 0])
    u = (g[:, None] == k).astype(float)
    n, C = u.T @ M["n"], (u.T @ M["couleur"])[:, :3] / (u.T @ M["noeuds"])[:, None]
    ok = (u.T @ M["T"] @ u > 0) & (np.linalg.norm(C[:, None] - C[None], axis=-1) < M["identique"][0]) & (np.minimum(n[:, None], n) > 0)
    return [(k[a], k[b]) for a, b in zip(*np.nonzero(np.triu(ok, 1)))]


def reunir(M, niveau=NIVEAU, seuil=SEUIL, graine=0, memo=None, contact=0):
    """Matière de chaque pièce. `seuil` 0 : pas d'épreuve du décor. `memo` : ce qui est déjà calculé, à garder d'un réglage à l'autre."""
    memo = {} if memo is None else memo
    if (niveau, contact) not in memo:
        ec = {"niveau": niveau[1], "ecart": 0.5, "aide" if niveau[0] == "ec" else "chance": niveau[2]} if isinstance(niveau, tuple) else {"niveau": niveau}
        memo[niveau, contact] = par_la_cote(M["T"], M["n"], bord=M["bord"], contact=contact, vetos=M.get("vetos", ()), **ec)
    g = memo[niveau, contact]
    while seuil:
        E, francs = [], set(candidats(M, g))
        for a, b in candidats(M, g, -np.inf) if M.get("serre") else francs:
            cle = graine, (g == a).tobytes(), (g == b).tobytes()
            if cle not in memo:
                memo[cle] = ecart_de_reflet(M, g == a, g == b, graine)
            E.append((memo[cle], a, b))
        E = [e for e in E if e[0] <= (seuil if e[1:] in francs else M["serre"])]  # faux pour NaN
        if not E:
            break
        _, a, b = min(E)
        g = np.where(g == b, a, g)  # la cote n'est pas relue : une moyenne ne dépasse pas la plus haute des deux, donc sans contact rien de neuf ne peut se réunir par elle
    while M.get("identique"):
        E = []
        for a, b in jumeaux(M, g):
            cle = graine, (g == a).tobytes(), (g == b).tobytes()
            if cle not in memo:
                memo[cle] = ecart_de_reflet(M, g == a, g == b, graine)
            E.append((memo[cle], a, b))
        E = [e for e in E if e[0] <= M["identique"][1]]  # faux pour NaN : sans reflet à comparer, rien n'est prouvé
        if not E:
            break
        _, a, b = min(E)
        g = np.where(g == b, a, g)
    return g[M["relais"]]


def reconcilier(M, g, autre, ensemble=0.6):
    """E162 : deux groupes que l'autre chaîne met ensemble se réunissent si leur cote est positive, le couple le plus sûr d'abord. `g` : groupe de chaque pièce. `autre` : groupe de chaque noeud dans l'autre carte.

    Le niveau exige un surplus de preuve pour réunir. Une seconde partition, faite autrement, en est un : le zéro de la chaîne, appris hors de l'objet, décide alors seul. Rend les groupes et les cotes des réunions faites."""
    g, faites = np.asarray(g).copy(), []
    C = np.zeros((len(M["n"]), int(autre.max()) + 1))
    np.add.at(C, (M["l"], autre), 1)
    while True:
        u, i = np.unique(g, return_inverse=True)
        A = np.zeros((len(u), len(M["n"])))
        A[i, np.arange(len(g))] = 1
        D, n, T = A @ C, A @ M["n"], A @ M["T"] @ A.T
        chez, part = D.argmax(1), D.max(1) / np.maximum(D.sum(1), 1)
        S = np.where((chez[:, None] == chez) & (part[:, None] >= ensemble) & (part >= ensemble) & (n[:, None] * n > 0), T / np.maximum(n[:, None] * n, 1e-9), -np.inf)
        S[np.tril_indices(len(u))] = -np.inf
        a, b = np.unravel_index(S.argmax(), S.shape)
        if not S[a, b] > 0:
            return g, faites
        faites.append((float(S[a, b]), int(u[a]), int(u[b])))
        g[g == u[b]] = u[a]


def groupes_de_carte(fichier, P):
    """Groupe de chaque noeud `P` dans la carte 3D `<objet>_surface.npz` d'une autre chaîne."""
    with np.load(fichier) as z:
        return z["matiere"].astype(np.int64)[cKDTree(z["points"]).query(np.asarray(P))[1]]


# ------------------------------------------------------------------------------------------------ mesurer un objet


def cote_entiere(fichier):
    """Cote d'un réseau entre ses appuis dans une vue, et ces appuis. Ce que rend `labo.reel.empiler.cote_reseau`, sans calculer les tuiles qu'il ne garde pas."""
    from labo.pyramide import melanger, par_niveau, reprendre

    la, ia, _ = reprendre(fichier)
    s = melanger(par_niveau([x for x in la if x[0] == "entier"], len(ia)), {"entier": 1})
    return (s + s.T) / 2, np.asarray(ia)


def nappe_des_reseaux(objet, cas, reseaux, a):
    """Appuis de chaque vue, et cote de chaque réseau entre les points de surface. Gardée dans `--nappes` : le long calcul ne se refait pas quand seule une tête change."""
    from labo.reel.empiler import lecture_de
    from labo.surface import RASANT, nappe

    lecture = {m: (Path(a.lectures) / m if a.lectures else lecture_de(objet, m)) / "lectures" for m in reseaux}
    cle = {m: (cas, [str(d), *((d / f"{c}.pt").stat().st_mtime for c in cas)]) for m, d in lecture.items()}
    fichier = a.nappes / f"{objet}.pt"
    garde = torch.load(fichier, weights_only=False) if fichier.exists() else {}
    if manque := [m for m in reseaux if m not in garde or garde[m]["cle"] != cle[m]]:
        V = []
        for c in cas:
            d, v = torch.load(a.rasters / f"{c}__0.pt", weights_only=False), {}
            for m in manque:
                v[f"S|{m}"], ia = cote_entiere(lecture[m] / f"{c}.pt")
            V.append(v | {"P": d["P"].float()[ia].numpy(), "N": d["N"].float()[ia].numpy(), "F": d["x"][INCLINAISON].float()[ia].clamp(RASANT, 1).numpy() ** 2, "ia": ia})
        s = nappe(V, [f"S|{m}" for m in manque])[4]
        garde |= {m: {"cle": cle[m], "S": s[f"S|{m}"].half()} for m in manque} | {"V": [{k: v[k] for k in ("P", "N", "F", "ia")} for v in V]}
        a.nappes.mkdir(parents=True, exist_ok=True)
        torch.save(garde, fichier)
    return garde["V"], {m: garde[m]["S"].float() for m in reseaux}


def sur_le_maillage(N, P, T, e):
    """Les points de surface, leur cote et leur matière, sans ceux qui viennent d'une cellule hors du maillage : leur point et leur normale valent zéro, et ils tomberaient tous dans la pièce la plus proche de l'origine."""
    vu = np.linalg.norm(N, axis=1) > 0.5
    return P[vu], T[np.ix_(vu, vu)], e[vu]


def reglages_de(objet, a):
    """Poids et zéro des avis. `--strict` : appris sans l'objet lu. Les poids communs l'ont vu, sauf `sneakers`, `minotaur` et `d12_jarre`, et `d05_bouilloire` y gagnait 0,09."""
    r = json.loads(a.reglages.read_text(encoding="utf-8"))[a.essai]
    return r["sans"].get(objet, r) if getattr(a, "strict", False) else r


def cote_des_points(objet, cas, a):
    """Points de surface, somme pesée des avis entre eux, leur matière (0 inconnue), le nom des matières, et la cote de chaque réseau physique entre les mêmes points. Comme `labo.reel.couples.nappe_de`, mais un objet sans annotation passe aussi. `sneakers` : zone de réglage seule."""
    from labo.reel.cotes import verite_de
    from labo.reel.empiler import cote_tete
    from labo.reel.moyenner import FACONS, cellules_de, cote_selon, vecteurs
    from labo.reel.zones import cote
    from labo.surface import BORNE, nappe

    r, membres = reglages_de(objet, a), a.essai.split("+")
    reseaux, moyennees = [m for m in membres if m.rstrip("~^#") not in a.tetes], [m for m in membres if m[-1] in FACONS]
    V, L = nappe_des_reseaux(objet, cas, reseaux, a)
    biais, E, noms = {}, [], []
    for c, v in zip(cas, V):
        for m in moyennees:
            v[f"Z|{m}"], biais[m] = vecteurs(a.tetes[m[:-1]], c, v["ia"])
        if autres := [m for m in moyennees if m[-1] != "~"]:
            d = torch.load(a.rasters / f"{c}__0.pt", weights_only=False)
            v["cellules"] = cellules_de(d)
            v |= {f"C|{m}": vecteurs(a.tetes[m[:-1]], c, np.arange(len(d["P"])))[0] for m in autres}
        for m in (m for m in membres if m in a.tetes):
            v[f"S|{m}"] = cote_tete(a.tetes[m], c, v["ia"])
        if not a.sans_verite:
            e, noms = verite_de(c, torch.load(a.rasters / f"{c}__0.pt", weights_only=False))
            E.append(np.maximum(e, 0)[v["ia"]])
    seules = [m for m in membres if m in a.tetes]
    P, N, _, pool, s = nappe(V, [f"S|{m}" for m in seules], valeurs=[f"Z|{m}" for m in moyennees])  # mêmes points que la nappe des réseaux : le tirage ne dépend que des appuis
    L |= {m: s[f"S|{m}"] for m in seules} | {m: cote_selon(m[-1], V, P, N, f"C|{m}", biais[m], s[f"Z|{m}"]) for m in moyennees}
    total = (sum(r["poids"][m] * L[m] for m in membres) - r["zero"]).clamp(-BORNE, BORNE).numpy()
    e = np.array([E[k][i] for k, i in pool]) if E else np.zeros(len(P), int)
    e = np.where(cote(P) == -1, e, 0) if objet == "sneakers" else e
    return *sur_le_maillage(N, P, total, e), noms, [sur_le_maillage(N, P, L[m].numpy(), e)[1] for m in reseaux]


def lire_atomes(d, rasters):
    """Sommes par atome sur toutes les vues : cellules, sûreté de chaque tranche d'angle, force du reflet pesée par elle, teinte du reflet, inclinaison et courbure."""
    n, A = len(d["S"]["n"]), 0
    for cas, i, sur in zip(d["cas"], d["noeud"], d["sur"]):
        x = np.nan_to_num(torch.load(rasters / f"{cas}__0.pt", weights_only=False)["x"].double().numpy()[:, sur.numpy()])
        w = np.expm1(x[COUVERTURE:COUVERTURE + B])
        w = np.minimum(w * (w > 0.3), 20)
        t = d["atome"][i].numpy()
        A = A + np.stack([np.bincount(t, y, n) for y in np.r_[np.ones((1, len(t))), w, w * x[PROFIL:PROFIL + B], x[TEINTE:TEINTE + 3], x[INCLINAISON:INCLINAISON + 2]]], 1)
    return A


def cellules(place, sur, t):
    """Pièce de chaque cellule d'une vue, cellules triées. `t` : pièce de celles du maillage. Une cellule hors du maillage prend la pièce la plus proche dans l'image."""
    from scipy import ndimage

    from labo.reel.frontieres import grille

    c, forme = np.sort(place["cellules"]).astype(np.int64), place["forme"]
    v = np.full(len(c), -1)
    v[np.asarray(sur)] = t
    g = grille(v, c, forme, -1)
    g = g[tuple(ndimage.distance_transform_edt(g < 0, return_distances=False, return_indices=True))]
    return g.reshape(-1)[c], {"forme": place["forme"], "origine": place["origine"], "cellules": c}


def resumer(d, l, P, T, e, reseaux=()):
    """Ce que `reunir` lit d'un objet. `d` : l'objet préparé, `l` : pièce de chaque nœud, `P`, `T`, `e` : points de surface, cote entre eux, matière, `reseaux` : la cote de chaque réseau physique entre ces points. Une pièce trop petite pour avoir un point suivra celle du point le plus proche."""
    K, noeud = int(l.max()) + 1, cKDTree(d["P"].numpy()).query(P)[1]
    piece = np.zeros(len(d["S"]["n"]), int)
    piece[d["atome"].numpy()] = l
    k, somme = l[noeud], lambda x: np.stack([np.bincount(piece, y, K) for y in np.asarray(x, float).T], 1)
    u = np.eye(K, dtype=np.float32)[k]
    n, noeuds = u.sum(0).astype(float), np.bincount(l, minlength=K)
    centre = np.stack([np.bincount(l, y, K) for y in d["P"].numpy().T], 1) / np.maximum(noeuds, 1)[:, None]
    relais = np.where(n > 0, np.arange(K), k[cKDTree(P).query(centre)[1]])
    T, bord = (u.T @ T @ u).astype(float), np.zeros((K, K))
    a, longueur = piece[d["aretes"].cpu().numpy()], d["longueur"].cpu().numpy()
    np.add.at(bord, (a[0], a[1]), longueur * (a[0] != a[1]))
    return {"objet": d["objet"], "T": (T + T.T) / 2, "bord": bord + bord.T, "n": n, "noeuds": noeuds, "relais": relais, "piece": piece, "couleur": somme(d["S"]["couleur"]), "l": l, "P": d["P"].numpy(), "N": d["N"].numpy(), "noeud": noeud, "e": e, "reseaux": np.array([u.T @ X @ u for X in reseaux], float).reshape(-1, K, K)}


def cas_de(objet, rasters):
    """Toutes les vues d'un objet qui ont leurs mesures dans ce dossier."""
    return sorted(f.name.removesuffix("__0.pt") for f in Path(rasters).glob(f"{objet}_*_v8__0.pt"))


def pres_des_pieces(P, noeuds, combien=1.5):
    """Les points de surface à moins de `combien` pas d'un nœud des pièces."""
    a = cKDTree(noeuds)
    tir = np.random.default_rng(0).choice(len(noeuds), min(4000, len(noeuds)), replace=False)
    return a.query(P)[0] < combien * np.median(a.query(noeuds[tir], k=2)[0][:, 1])


def mesures_de(sortie, essai, objet):
    return sortie / "mesures" / essai.replace("|", "_") / f"{objet}.pt"


def mesurer(objet, a):
    """Tout ce qu'un objet demande, gardé dans `<sortie>/mesures/<essai>` tant que ni les pièces, ni la chaîne ne changent."""
    from labo import pieces3d as p3

    torch.set_num_threads(1)
    fichier, r = mesures_de(a.sortie, a.essai, objet), reglages_de(objet, a)
    age = lambda dossier, motif: max((f.stat().st_mtime for f in Path(dossier).glob(motif)), default=0)
    pieces = [age(a.dossier, f"{objet}.pt"), age(a.decoupe / objet / "3d", "*_surface.npz")] if a.decoupe else [age(a.dossier, f"{objet}.pt"), hashlib.sha256(a.regles.read_bytes()).hexdigest()]
    cle = [a.essai, r["poids"], r["zero"], {t: [(x, age(x, f"{objet}_*.npz")) for x in d.split("+")] for t, d in a.tetes.items()}, str(a.dossier), str(a.decoupe), pieces, str(a.rasters), str(a.lectures), a.sans_verite, *([str(a.toutes)] if getattr(a, "toutes", None) else []), "bord, points du maillage seuls, réseaux"]  # le dernier mot change quand les mesures gardées changent de forme
    if fichier.exists() and (M := torch.load(fichier, weights_only=False))["cle"] == cle:
        return M
    d = p3.charger(a.dossier, objet, a.dev)
    if a.decoupe:
        with np.load(a.decoupe / objet / "3d" / f"{objet}_surface.npz") as z:
            l = z["matiere"].astype(np.int64)
    else:
        l = p3.pieces(d, json.loads(a.regles.read_text(encoding="utf-8")), vues=False)[3]
    d["S"] = {k: x.cpu() for k, x in d["S"].items()}
    ou = argparse.Namespace(**{**vars(a), "rasters": a.toutes}) if getattr(a, "toutes", None) else a
    P, T, e, noms, reseaux = cote_des_points(objet, cas_de(objet, a.toutes) if ou is not a else d["cas"], ou)
    if ou is not a:  # un endroit que les vues des pièces ne montrent pas tomberait dans la pièce la plus proche, souvent d'une autre matière
        ici = pres_des_pieces(P, d["P"].numpy())
        P, T, e, reseaux = P[ici], T[np.ix_(ici, ici)], e[ici], [x[np.ix_(ici, ici)] for x in reseaux]
    M = resumer(d, l, P, T, e, reseaux) | {"cle": cle, "noms": noms, "atomes": lire_atomes(d, a.rasters), "vues": {}}
    M["sommes"] = np.stack([np.bincount(M["piece"], y, len(M["n"])) for y in M["atomes"].T], 1)
    for cas, i, sur in zip(d["cas"], d["noeud"], d["sur"]):
        M["vues"][cas] = cellules(torch.load(a.rasters / f"{cas}__0.pt", weights_only=False)["place"], sur, l[i.numpy()])
    fichier.parent.mkdir(parents=True, exist_ok=True)
    torch.save(M, fichier)
    return M


# ------------------------------------------------------------------------------------------------ écrire et noter


def ecrire(M, g, niveau, but):
    """Une matière par cellule de chaque vue et par nœud de la surface, aux mêmes numéros, la plus étendue d'abord. Rend leur nombre."""
    noms, i = np.unique(g, return_inverse=True)
    rang = np.argsort(np.argsort(-np.bincount(i, M["noeuds"]), kind="stable"))[i].astype(np.uint8 if len(noms) < 255 else np.uint16)
    but.mkdir(parents=True, exist_ok=True)
    for cas, (t, place) in M["vues"].items():
        np.savez_compressed(but / f"{cas}.npz", e=rang[t], tous=rang[t][None], decalages=np.array([niveau]), **place)
    np.savez_compressed(but / f"{M['objet']}_surface.npz", points=M["P"], normales=M["N"], matiere=rang[M["l"]])
    return len(noms)


def entiere(M, par_noeud):
    """Part des points du plus grand groupe : la note d'un objet d'une seule matière."""
    return float(np.bincount(par_noeud[M["noeud"]]).max() / len(M["noeud"]))


def ari(M, par_noeud):
    """ARI sur les points de surface dont la matière est connue. NaN sans vérité."""
    from labo.reel.zones import ari_table, table

    q = M["e"] > 0
    return ari_table(table(M["e"][q], par_noeud[M["noeud"]][q])[0]) if q.any() else float("nan")


def officielle(objet, dossier):
    """La note de surface de `labo.reel.pile`, écrite dans `note.txt` comme lui. `sneakers` : zone de réglage. `plate` : la part restée d'un seul tenant."""
    from labo.reel import avis, zones

    if objet in ("sneakers", "plate"):
        n = zones.noter(objet, dossier / "3d", "reglage" if objet == "sneakers" else "tout")["principale"]
        note = n["ari"] if objet == "sneakers" else 1 - n["detachee"], n["groupes"]
    else:
        note = avis.noter(objet, dossier)
    (dossier / "note.txt").write_text(f"{note[0]} {note[1]}")
    return note[0]


def nom_de(a, niveau):
    return f"{a.essai}{'_sans_decor' if a.sans_decor else ''}{f'_contact{a.contact:g}' if a.contact else ''}{f'_trame{a.trame[1]:g}' if a.trame else ''}{f'_plus{a.plus[1]:g}' if a.plus else ''}{'_pic' if a.pic else ''}{'_lisse' if a.lisse else ''}{'_serre' if a.serre else ''}{'_identique' if a.identique[0] else ''}{f'_doute{a.doute:g}' if a.doute != 1 else ''}{f'_vlm{a.vlm[1]:g}' if a.vlm else ''}{'_miroir' if a.miroir else ''}{f'_mates{a.mates:g}' if a.mates else ''}{'_accord' if a.autre else ''}".replace("|", "_") + (f"@{dire_niveau(niveau)}" if niveau else "")


def faire_un(objet, a):
    M, memo, L = mesurer(objet, a), {}, []
    brut = M
    assert a.trame or not a.mates, "--mates va avec --trame"
    M = avec_doute(M, a.doute)
    M = avec_trame(M, *a.trame, miroir=a.miroir, mates=a.mates) if a.trame else M
    M = avec_identique(avec_serre(avec_lisse(avec_pic(avec_plus(M, *a.plus) if a.plus else M, a.pic), a.lisse), a.serre), *a.identique)
    nos = M  # le niveau ne dépend que de nos avis : celui du grand modèle a déjà son zéro
    if a.vlm:
        from labo import vlm

        M = vlm.avec_avis(M, brut, a.vlm[2], a.vlm[0], a.vlm[1], a.trame[0] if a.trame else None)
    for x in a.niveaux:
        carte = a.sortie / nom_de(a, x)
        x = niveau_relatif(nos, *x) if isinstance(x, tuple) and x[0] not in ("ec", "ap") else x
        g = reunir(M, x, 0 if a.sans_decor else a.seuil, memo=memo, contact=a.contact)
        if a.autre:
            g, faites = reconcilier(M, g, groupes_de_carte(Path(str(a.autre).replace("{objet}", objet)) / objet / "3d" / f"{objet}_surface.npz", M["P"]))
            if faites:
                print(f"{objet} : réunis d'après l'autre chaîne, cotes " + ", ".join(f"{c:+.2f}" for c, _, _ in faites), flush=True)
        L.append(ecrire(M, g, x, carte / objet / "3d"))
        (carte / "reunion.json").write_text(json.dumps({"essai": a.essai, "niveau": x, "seuil": 0 if a.sans_decor else a.seuil, "contact": a.contact, "trame": [str(a.trame[0]), a.trame[1]] if a.trame else None, "plus": [str(a.plus[0]), a.plus[1]] if a.plus else None, "pic": str(a.pic) if a.pic else None, "lisse": str(a.lisse) if a.lisse else None, "serre": a.serre, "identique": list(a.identique), "doute": a.doute, "vlm": [str(a.vlm[0]), a.vlm[1]] if a.vlm else None}), encoding="utf-8")
    return objet, len(M["n"]), L


def noter_un(objet, a):
    """{carte: ARI de la carte écrite puis des autres tirages d'atomes, part détachée du plus grand groupe, note officielle}."""
    M, memo, R = {}, {}, {}
    for carte in a.cartes:
        f = carte / objet / "3d" / f"{objet}_surface.npz"
        if f.exists():
            r = json.loads((carte / "reunion.json").read_text(encoding="utf-8"))
            if M.get("essai") != [r["essai"], r.get("trame"), r.get("plus"), r.get("pic"), r.get("lisse"), r.get("serre", 0), r.get("identique", [0, 0]), r.get("doute", 1)]:
                M, memo = avec_trame(avec_doute(torch.load(mesures_de(a.sortie, r["essai"], objet), weights_only=False), r.get("doute", 1)), *(r.get("trame") or (None, 0))), {}
                M = avec_identique(avec_serre(avec_lisse(avec_pic(avec_plus(M, *(r.get("plus") or (None, 0))), r.get("pic")), r.get("lisse")), r.get("serre", 0)), *r.get("identique", (0, 0))) | {"essai": [r["essai"], r.get("trame"), r.get("plus"), r.get("pic"), r.get("lisse"), r.get("serre", 0), r.get("identique", [0, 0]), r.get("doute", 1)]}
            with np.load(f) as z:
                e = z["matiere"]
            autres = [ari(M, reunir(M, r["niveau"], r["seuil"], t, memo, r["contact"])[M["l"]]) for t in TIRAGES[1:]] if r["seuil"] else []
            R[carte.name] = {"tirages": [ari(M, e), *autres], "detachee": float(1 - np.bincount(e).max() / len(e)), "officielle": officielle(objet, carte / objet) if a.officielle else None}
    return objet, R


# ------------------------------------------------------------------------------------------------ juger une liste d'avis


def essayer_un(objet, a):
    """ARI de chaque réglage de la grille, puis la part restée entière si l'objet n'a qu'une matière : deux fois [tirages, niveaux, contacts, seuils, poids de la trame]."""
    M, G = mesurer(objet, a), []
    for p in POIDS_TRAME if a.trame else (0,):
        N, memo = avec_trame(M, a.trame, p), {}
        groupes = [[[[reunir(N, x, s, t, memo, c)[M["l"]] for s in SEUILS] for c in CONTACTS] for x in NIVEAUX] for t in TIRAGES]
        G.append([[[[[f(M, g) for g in s] for s in c] for c in x] for x in groupes] for f in (ari, entiere if objet in SEULES else ari)])
    return objet, np.moveaxis(np.array(G), 0, -1)


def choisir(A):
    """Meilleur réglage d'objets notés [objets, niveaux, contacts, seuils], ou avec les poids de la trame en plus. Niveaux et contacts sont adoucis par leurs voisins : un réglage qui ne tient qu'à un cran ne compte pas."""
    m = A.mean(0)
    for axe in (0, 1):
        if m.shape[axe] > 1:
            p = np.concatenate([m.take([0], axe), m, m.take([-1], axe)], axe)
            i = np.arange(m.shape[axe])
            m = p.take(i, axe) / 4 + p.take(i + 1, axe) / 2 + p.take(i + 2, axe) / 4
    if m.ndim > 3:
        fort = np.flatnonzero(m.max((0, 1, 2)) >= m.max() - PRESQUE)[-1]
        return (*np.unravel_index(m[..., fort].argmax(), m.shape[:3]), fort)
    return np.unravel_index(m.argmax(), m.shape)


def de_cote(A):
    """Note de chaque objet au réglage choisi sur les autres, et ces réglages. `A` : {objet: [niveaux, contacts, seuils]}. `HORS_REGLE` ne sert jamais à choisir."""
    C = {o: choisir(np.stack([A[p] for p in A if p != o and p not in HORS_REGLE])) for o in A}
    return {o: float(A[o][C[o]]) for o in A}, C


def d_un_jeu_a_l_autre(A, appris, juges):
    """Note de chaque objet de `juges` au réglage choisi sur `appris`."""
    c = choisir(np.stack([A[o] for o in appris if o not in HORS_REGLE]))
    return {o: float(A[o][c]) for o in juges}, c


def juger(A):
    """{version: notes} d'une grille {objet: [tirages, niveaux, contacts, seuils]}, ou avec les poids de la trame en plus. Chaque note est une moyenne des tirages, et vient d'un réglage choisi ailleurs."""
    A = {o: x if x.ndim > 4 else x[..., None] for o, x in A.items()}
    reels, rendus, R = [o for o in A if o not in DEV2], [o for o in A if o in DEV2], {}
    dire = lambda c: " ".join(f"{axe[i]:g}" for axe, i in zip((NIVEAUX, CONTACTS, SEUILS, POIDS_TRAME), c))
    seule = next(iter(A.values())).shape[-1] == 1
    for nom, part in VERSIONS.items():
        if nom == "trame" and seule:
            continue
        D = [{o: x[t][part] for o, x in A.items()} for t in TIRAGES]
        N = [de_cote(d) for d in D]
        m = np.mean([list(d.values()) for d in D], (0, 1))
        r = {"objets": {o: float(np.mean([n[o] for n, _ in N])) for o in A}, "par_tirage": [float(np.mean(list(n.values()))) for n, _ in N], "choix": {}, "commun": [float(m.max()), dire(np.unravel_index(m.argmax(), m.shape))]}
        for c in N[0][1].values():
            r["choix"][dire(c)] = r["choix"].get(dire(c), 0) + 1
        for sens, x, y in (("rendus vers réels", rendus, reels), ("réels vers rendus", reels, rendus)):
            if x and y:
                r[sens] = float(np.mean([list(d_un_jeu_a_l_autre(d, x, y)[0].values()) for d in D]))
        R[nom] = r | {"moyenne": float(np.mean(r["par_tirage"]))}
    return R


def bilan(A):
    """Le tableau d'`essayer`, et ce qu'il contient. `A` : {objet: [tirages, niveaux, contacts, seuils]}."""
    R = juger(A)
    print("réglages : niveau, contact, seuil" + (", poids de la trame\n" if "trame" in R else "\n") + f"{'':10s}{'objet de côté':>15s}{'par tirage':>22s}{'rendus vers réels':>19s}{'réels vers rendus':>19s}{'meilleur commun':>17s}")
    for n, r in R.items():
        print(f"{n:10s}{r['moyenne']:15.3f}{' '.join(f'{x:.3f}' for x in r['par_tirage']):>22s}{r.get('rendus vers réels', np.nan):19.3f}{r.get('réels vers rendus', np.nan):19.3f}{r['commun'][0]:17.3f}  ({r['commun'][1]})   choisis {r['choix']}")
    print(f"\n{'objet de côté':14s}" + "".join(f"{n:>9s}" for n in R))
    for o in A:
        print(f"{o:14s}" + "".join(f"{r['objets'][o]:9.3f}" for r in R.values()))
    M = {o: (x if x.ndim > 4 else x[..., None]).mean(0) for o, x in A.items()}
    for titre, colonnes, part in (("seuil, sans contact", SEUILS, np.s_[:, 0, :, 0]), (f"contact, au seuil {SEUIL:g}", CONTACTS, np.s_[:, :, SEUILS.index(SEUIL), 0]), (f"poids de la trame, sans contact, au seuil {SEUIL:g}", POIDS_TRAME, np.s_[:, 0, SEUILS.index(SEUIL)]))[:3 if "trame" in R else 2]:
        print(f"\nmoyenne de tous les objets par niveau et par {titre}, puis `sneakers`\n{'':8s}" + "".join(f"{x:>7g}" for x in colonnes))
        for i, x in enumerate(NIVEAUX):
            print(f"{x:+8.2f}" + "".join(f"{y:7.3f}" for y in np.mean([m[part][i] for m in M.values()], 0)) + ("   " + "".join(f"{y:7.3f}" for y in M["sneakers"][part][i]) if "sneakers" in M else ""))
    return {"versions": R, "grille": {o: x.tolist() for o, x in A.items()}}


def tableau(R):
    """Le tableau de `noter`. `R` : {objet: {carte: notes}}."""
    cartes = list(dict.fromkeys(c for r in R.values() for c in r))
    ligne = lambda nom, v, d=3: print(f"{nom:24s}" + "".join(f"{x:>10s}" if isinstance(x, str) else f"{x:10.{d}f}" if x == x else f"{'':>10s}" for x in v))
    for debut in dict.fromkeys(c.partition("@")[0] for c in cartes):
        ici = sorted((c for c in cartes if c.partition("@")[0] == debut), key=lambda c: float(c.partition("@")[2] or 0))
        lire = lambda f: [[f(r[c]) if c in r else np.nan for c in ici] for r in R.values()]
        print(f"\n{debut}")
        ligne("ARI sur les points", [c.partition("@")[2] or "0" for c in ici])
        for o, v in zip(R, lire(lambda n: n["tirages"][0])):
            ligne(o, v)
        ligne("moyenne", np.nanmean(lire(lambda n: n["tirages"][0]), 0))
        for t in TIRAGES[1:]:
            if all(len(r[c]["tirages"]) > t for r in R.values() for c in ici if c in r):
                ligne(f"  tirage {t}", np.nanmean(lire(lambda n: n["tirages"][t]), 0))
        bougent = sorted({o for o, r in R.items() for c in ici if c in r and np.ptp(r[c]["tirages"]) > 0.01})
        print("  change de plus de 0,01 d'un tirage à l'autre :", ", ".join(bougent) or "aucun objet")
        for o in (o for o in SEULES if o in R):
            ligne(f"détachée, {o}", [R[o][c]["detachee"] if c in R[o] else np.nan for c in ici], 4)  # une miette suffit à mettre l'ARI à 0
        if any(r[c]["officielle"] is not None for r in R.values() for c in ici if c in r):
            for o, v in zip(R, lire(lambda n: n["officielle"])):
                ligne(f"officielle, {o}", v)
            ligne("officielle, moyenne", np.nanmean(lire(lambda n: n["officielle"]), 0))


def principal(argv=None):
    from labo.reel.couples import TOUS

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    for n in ("faire", "essayer", "noter"):
        q = s.add_parser(n)
        if n != "noter":
            q.add_argument("dossier", type=Path, help="le dossier de `labo.pieces3d preparer`")
            q.add_argument("reglages", type=Path, help="les poids écrits par `labo.reel.moyenner`")
        q.add_argument("sortie", type=Path)
        q.add_argument("--objets", type=lambda x: x.split(","), default=list(TOUS))
        q.add_argument("--fils", type=int, default=3)
        if n == "noter":
            q.add_argument("--officielle", action="store_true")
            q.add_argument("--json", type=Path)
            continue
        q.add_argument("--essai", required=True)
        q.add_argument("--tetes", type=lambda x: x.split("=", 1), nargs="*", default=[])
        q.add_argument("--regles", type=Path, help="règles de `labo.pieces3d apprendre`, `<dossier>/regles.json` par défaut")
        q.add_argument("--decoupe", type=Path, help="les pièces déjà écrites par `labo.pieces3d decouper`, au lieu de les refaire")
        q.add_argument("--rasters", type=Path, default=S / "e102/refs")
        q.add_argument("--toutes", type=Path, help="les avis se lisent sur toutes les vues de ce dossier de mesures. Les pièces et les cartes gardent leurs vues (E214)")
        q.add_argument("--nappes", type=Path, default=S / "nappes_reseaux", help="où garder la cote des réseaux entre les points")
        q.add_argument("--lectures", type=Path, help="`<dossier>/<réseau>` au lieu des lectures de développement")
        q.add_argument("--strict", action="store_true", help="poids et zéro des avis appris sans l'objet lu")
        q.add_argument("--sans_verite", action="store_true", help="un objet sans annotation : il se réunit, il ne se note pas")
        q.add_argument("--dev", default="cpu", help="où se découpent les pièces")
        if n == "faire":
            q.add_argument("--niveaux", type=lambda x: [lire_niveau(y.strip()) for y in x.split(",")], default=[NIVEAU])
            q.add_argument("--seuil", type=float, default=SEUIL)
            q.add_argument("--contact", type=float, default=0)
            q.add_argument("--trame", type=lambda x: (Path(x.rpartition(":")[0]), float(x.rpartition(":")[2])), help="<dossier de labo.trame decrire>:<poids>")
            q.add_argument("--plus", type=lambda x: (Path(x.rpartition(":")[0]), float(x.rpartition(":")[2])), help="<dossier de labo.translucide decrire>:<poids>, une mesure au pixel de plus, qui ne sait que séparer")
            q.add_argument("--pic", type=Path, help="couleur du reflet de chaque pièce (`labo.pic lire`) : un veto entre groupes (E201)")
            q.add_argument("--lisse", type=Path, help="rugosité de chaque pièce (`labo.pbr_lampes pieces`) : un veto entre groupes non métalliques (E205)")
            q.add_argument("--serre", type=float, nargs="?", const=SERRE, default=0, help="l'épreuve du décor se tente aussi sous la borne de cote, si les reflets sont les mêmes à si peu près (E198)")
            q.add_argument("--identique", type=lambda t: tuple(map(float, t.split(":"))), default=(0, 0), help="écart de teinte et écart de reflet sous lesquels deux groupes de cote positive se réunissent quel que soit le niveau (E248)")
            q.add_argument("--doute", type=float, default=1, help="part du réseau physique entre deux pièces dont l'une brille, le reste va à l'avis visuel (E251). 1 : partout pareil")
            q.add_argument("--vlm", type=lambda t: (lambda d, w, p: (Path(d), float(w), [Path(x) for x in p.split(",")]))(*t.rsplit(":", 2)), help="<réponses>:<poids>:<planches,...> : l'avis plafonné d'un grand modèle de vision et langage (labo.vlm, E255)")
            q.add_argument("--sans_decor", action="store_true")
            q.add_argument("--autre", help="cartes d'une autre chaîne (`<dossier>/<objet>/3d`, `{objet}` permis) : les groupes qu'elle réunit se réunissent si leur cote est positive (E162)")
            q.add_argument("--mates", type=float, default=0, help="preuve de plus demandée entre deux pièces mates (E171)")
            q.add_argument("--miroir", action="store_true", help="une pièce jamais vue près du miroir n'est pas dite mate (E161)")
        else:
            q.add_argument("--trame", type=Path, help="le dossier de labo.trame decrire, son poids se choisit dans la grille")
    a = p.parse_args([f" {x}" if x[:1] == "-" and x[1:2].isdigit() else x for x in (sys.argv[1:] if argv is None else argv)])  # `--niveaux -1,-0.6` n'est pas une option
    assert "straw_hat" not in a.objets, "straw_hat ne se lit pas ici"
    assert a.commande != "essayer" or not a.sans_verite and len(a.objets) > 2, "sans vérité ou sans autres objets, rien ne se juge"
    if a.commande == "noter":
        a.cartes = sorted(f.parent for f in a.sortie.glob("*/reunion.json"))
        a.objets = [o for o in a.objets if any((c / o / "3d").exists() for c in a.cartes)]
    else:
        a.tetes, a.regles = dict(a.tetes), a.regles or a.dossier / "regles.json"
    with ProcessPoolExecutor(a.fils) as ex:
        if a.commande == "faire":
            for o, pieces, L in ex.map(partial(faire_un, a=a), a.objets):
                print(f"{o:14s} {pieces:4d} pièces, matières par niveau " + " ".join(f"{dire_niveau(x)}:{k}" for x, k in zip(a.niveaux, L)), flush=True)
            return
        R = dict(ex.map(partial(noter_un if a.commande == "noter" else essayer_un, a=a), a.objets))
    if a.commande == "noter":
        tableau(R)
        if a.json:
            a.json.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")
    else:
        print("ARI partout")
        B = {"ari": bilan({o: x[0] for o, x in R.items()})}
        print("\n\nLes objets d'une seule matière notés par la part restée entière")
        B["entiere"] = bilan({o: x[1] for o, x in R.items()})
        (a.sortie / f"essai_{a.essai}{f'_{a.trame.name}' if a.trame else ''}.json".replace("|", "_")).write_text(json.dumps(B["ari"] | {"entiere": B["entiere"]}, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()
