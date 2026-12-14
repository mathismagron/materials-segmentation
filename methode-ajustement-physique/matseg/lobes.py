"""E027 : lobe de reflet par point, matériaux candidats, nombre de matériaux par l'énergie de la coupe.

Mélange des pistes de la branche :
- de E024 (Mathis) : réflectance apparente q = π I / (E n·l), diffus libre par point, par pose et par canal, profil
  GGX à masquage de Smith corrélé. La couleur diffuse disparaît par le centrage de chaque pose
- ajout : l'amplitude du lobe est libre par point et par canal au lieu d'un F0 de 4 % imposé. Un métal (F0 de 0,5 à 1)
  et la couleur de son reflet (Q14) deviennent visibles, et un point sans reflet observable ne penche vers aucun lobe
- de E016 : coûts par point en nats, coupe de graphe, retrait des matériaux un à un tant qu'il coûte moins qu'un
  seuil (`chaine.chemin_d_elagage`). Le nombre de matériaux n'est jamais donné

Les sommes par point (Sqq, Sqs, Sss) suffisent à évaluer exactement le coût de n'importe quel lobe (α, A) : le
regroupement et la coupe ne relisent pas les mesures.
"""

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage

from matseg import ajustement as aj
from matseg import chaine
from matseg.echelle import ECHELLE_RVB

ALPHAS = np.geomspace(0.0015, 0.95, 48)
NL_MINI = 0.35
ANGLE_CENTRE = 0.0  # degrés : E024 écartait le centre des pics (1,5°). Gardé ici : les reflets les plus nets ne se voient que là
LED_MINI = 5
PROCHE = 6.0  # degrés : une occasion de voir un reflet net
EXPLIQUE_MINI = 0.5  # part de la variance entre LED expliquée par le lobe pour qu'un point propose un matériau
OCCASIONS_MINI = 2
SUPPORT_MINI = 20
TOLERANCE = 6.0  # facteur sur α et sur l'amplitude à l'intérieur d'un matériau : pixel d8, normales, rugosité variable
NUISANCE = True  # retire aussi, par vue, une forme (1 - n·l)^5 : le diffus sous un vernis baisse en incidence rasante
# E033 : formes de diffus retirées par vue, chacune avec un coefficient libre par point, par vue et par canal. Un
# coefficient libre par canal absorbe toute couleur : ce qui est retiré ne peut pas porter l'albédo dans la décision.
# None garde le comportement d'E027 (seule la forme rasante, selon NUISANCE).
FORMES_DIFFUS = None  # par exemple ("rasant", "retro", "nl")
GRIS = False  # E033 : amplitude du lobe commune aux trois canaux (le reflet d'un diélectrique est gris)
MARGE = 0.1  # log du rapport des coûts entre les deux meilleurs matériaux pour qu'un point serve d'ancre
PROPAGER = True
TOLERANCE_REGROUPEMENT = 3.0  # facteur qui sépare deux candidats au regroupement, plus fin que la famille
ALPHA_AILE = 0.03  # sous cette largeur, deux lobes de même A α² sont regroupés : leur largeur mesurée dépend des pixels touchés
NOMBRE = "ancres"  # "ancres" : un matériau reste s'il a ANCRES_MINI ancres. "energie" : élagage d'E016
ANCRES_MINI = 15
LAM = chaine.LAM
SEUIL = chaine.SEUIL_MATERIAU


def lobe(nl, nv, nh, vh, alpha):
    """π D(h) V(l, v) de GGX : le reflet en réflectance apparente pour une amplitude (F0) de 1."""
    a2 = alpha * alpha
    d = a2 / (1 - (1 - a2) * nh**2) ** 2
    return d / (2 * (nl * np.sqrt(a2 + (1 - a2) * nv**2) + nv * np.sqrt(a2 + (1 - a2) * nl**2)))


def statistiques(d, alphas=ALPHAS, angle_centre=None, lot=12000):
    """Sommes par point sur les mesures centrées par pose : Sqq (N, 3), Sqs (N, α, 3), Sss (N, α), n et occasions."""
    angle_centre = ANGLE_CENTRE if angle_centre is None else angle_centre
    n_pts = len(d["p"])
    S = {"qq": np.zeros((n_pts, 3)), "qs": np.zeros((n_pts, len(alphas), 3)), "ss": np.zeros((n_pts, len(alphas))),
         "n": np.zeros(n_pts), "occasions": np.zeros(n_pts)}
    for debut in range(0, len(d["point"]), lot):
        s = slice(debut, debut + lot)
        i = d["point"][s]
        n, v, l = d["n"][i], d["v"][s], d["l"][s]
        nl = np.einsum("njk,nk->nj", l, n)
        nv = np.broadcast_to((n * v).sum(1)[:, None], nl.shape)
        vh = np.sqrt(np.clip((1 + d["lv"][s]) / 2, 1e-6, 1))
        nh = ((nl + nv) / (2 * vh)).clip(-1, 1)
        bon = (d["drapeaux"][s] == 0) & (nl > NL_MINI) & (nv > NL_MINI) & (nh < np.cos(np.radians(angle_centre)))
        bon &= bon.sum(1, keepdims=True) >= LED_MINI
        w = bon.astype(np.float64)
        poids = np.maximum(w.sum(1, keepdims=True), 1)
        q = np.pi * d["m"][s].astype(np.float64) / np.maximum(nl, 0.01)[..., None]
        qc = (q - (w[..., None] * q).sum(1, keepdims=True) / poids[..., None]) * bon[..., None]
        if FORMES_DIFFUS:
            G = formes_diffus(nl, nv, d["lv"][s], w, poids, bon, l)
            Ginv = np.linalg.pinv(np.einsum("rlk,rlm->rkm", G, G), rcond=1e-8, hermitian=True)
            qc = qc - np.einsum("rlk,rkm,rmc->rlc", G, Ginv, np.einsum("rlk,rlc->rkc", G, qc))
        elif NUISANCE:
            g = (1 - nl.clip(0, 1)) ** 5
            gc = (g - (w * g).sum(1, keepdims=True) / poids) * bon
            gg = np.maximum((gc * gc).sum(1, keepdims=True), 1e-12)
            qc = qc - ((qc * gc[..., None]).sum(1, keepdims=True) / gg[..., None]) * gc[..., None]
        S["n"] += np.bincount(i, w.sum(1), n_pts)
        S["occasions"] += np.bincount(i, (bon & (nh > np.cos(np.radians(PROCHE)))).sum(1), n_pts)
        for c in range(3):
            S["qq"][:, c] += np.bincount(i, (qc[..., c] ** 2).sum(1), n_pts)
        nlc, nvc = nl.clip(NL_MINI, 1), nv.clip(NL_MINI, 1)
        for j, a in enumerate(alphas):
            f = lobe(nlc, nvc, nh, vh, a)
            fc = (f - (w * f).sum(1, keepdims=True) / poids) * bon
            if FORMES_DIFFUS:
                fc = fc - np.einsum("rlk,rkm,rm->rl", G, Ginv, np.einsum("rlk,rl->rk", G, fc))
            elif NUISANCE:
                fc = fc - ((fc * gc).sum(1, keepdims=True) / gg) * gc
            S["ss"][:, j] += np.bincount(i, (fc * fc).sum(1), n_pts)
            for c in range(3):
                S["qs"][:, j, c] += np.bincount(i, (qc[..., c] * fc).sum(1), n_pts)
    if GRIS:
        # Amplitude commune aux trois canaux : avec Sqs remplacé par sa moyenne sur les canaux, l'amplitude libre par
        # canal devient la même pour les trois, et le coût d'une amplitude grise reste exact.
        S["qs"] = np.repeat(S["qs"].mean(2, keepdims=True), 3, axis=2)
    return S


def formes_diffus(nl, nv, lv, w, poids, bon, l=None):
    """Formes de diffus centrées par vue (lignes, LED, k), nulles hors des mesures gardées.

    - rasant : (1 - n·l)^5, le diffus sous un vernis baisse en incidence rasante (E027)
    - retro : l·v, la rétrodiffusion d'un diffus rugueux (Oren-Nayar) monte quand la lumière rejoint la vue
    - nl : n·l, un diffus qui ne suit pas exactement Lambert
    - lambert_libre : l_x / n·l, l_y / n·l, l_z / n·l. Avec un coefficient libre par canal, c'est un diffus de Lambert
      dont la normale et l'albédo sont libres dans chaque vue : il absorbe l'effet d'une normale fausse sur le diffus,
      qui vaut albédo × (n_vraie·l) / (n·l) et porte donc la couleur (E033). La constante est dans son étendue

    Une forme qui ne dépend que de n·v est constante dans une vue : le centrage la retire déjà.
    """
    nlc = nl.clip(0, 1)
    table = {"rasant": (1 - nlc) ** 5, "retro": np.broadcast_to(lv, nl.shape).astype(np.float64), "nl": nlc}
    colonnes = []
    for nom in FORMES_DIFFUS:
        if nom == "lambert_libre":
            colonnes += [l[..., k] / np.maximum(nl, 0.01) for k in range(3)]
        else:
            colonnes.append(table[nom])
    G = np.stack(colonnes, -1)
    G = (G - (w[..., None] * G).sum(1, keepdims=True) / poids[..., None]) * bon[..., None]
    return G


def cout(S, j, A):
    """Coût (somme des carrés) de chaque point pour le lobe d'indice j et d'amplitude A (3 canaux), A ≥ 0."""
    A = np.asarray(A, float)
    return S["qq"].sum(1) - (2 * A * S["qs"][:, j] - A * A * S["ss"][:, j, None]).sum(1)


def meilleur_lobe(S):
    """Par point : indice du meilleur α, amplitude par canal, part de la variance expliquée."""
    A = np.clip(S["qs"] / np.maximum(S["ss"][..., None], 1e-30), 0, None)
    reste = S["qq"].sum(1)[:, None] - (2 * A * S["qs"] - A * A * S["ss"][..., None]).sum(2)
    j = reste.argmin(1)
    total = np.maximum(S["qq"].sum(1), 1e-30)
    return j, A[np.arange(len(j)), j], 1 - reste[np.arange(len(j)), j] / total


def effectif(alpha, A):
    """Lobe ramené à une largeur d'au moins `ALPHA_AILE`, à A α² constant : deux lobes plus étroits que le centre
    écarté qui ont le même A α² donnent les mêmes ailes et ne se distinguent pas."""
    ae = np.maximum(alpha, ALPHA_AILE)
    return ae, A * ((alpha / ae) ** 2)[..., None]


def candidats(S, alphas=ALPHAS):
    """Matériaux proposés par les points au lobe net, regroupés en largeur et amplitude effectives et en teinte."""
    j, A, explique = meilleur_lobe(S)
    gris = A.mean(1)
    forts = np.flatnonzero((explique >= EXPLIQUE_MINI) & (S["occasions"] >= OCCASIONS_MINI) & (gris > 0)
                           & (j < len(alphas) - 1))
    liste = [(None, np.zeros(3))]
    if len(forts) < SUPPORT_MINI:
        return liste, {"points_forts": int(len(forts))}
    ae, Ae = effectif(alphas[j[forts]], A[forts])
    teinte = A[forts] / gris[forts, None]
    z = np.column_stack([np.log(ae) / np.log(TOLERANCE_REGROUPEMENT), np.log(Ae.mean(1)) / np.log(TOLERANCE_REGROUPEMENT),
                         teinte[:, 0] / 0.15, teinte[:, 2] / 0.15])
    rng = np.random.default_rng(0)
    rang = np.arange(len(forts)) if len(forts) <= 4000 else np.sort(rng.choice(len(forts), 4000, replace=False))
    groupes = fcluster(linkage(z[rang], "average"), 1.0, "distance")
    r = np.sqrt(TOLERANCE)
    for g in np.unique(groupes):
        membres = rang[groupes == g]
        a_e = float(np.exp(np.median(np.log(ae[membres]))))
        A_e = np.median(Ae[membres], axis=0)
        t_e = np.median(teinte[membres], axis=0)
        # Soutien : tous les points forts dans la famille du centre, pas seulement ceux de son groupe.
        soutien = ((np.abs(np.log(ae / a_e)) <= np.log(r)) & (np.abs(np.log(Ae.mean(1) / A_e.mean())) <= np.log(r))
                   & (np.abs(teinte - t_e).max(1) <= 0.15)).sum()
        if soutien >= SUPPORT_MINI:
            liste.append((int(np.abs(np.log(alphas / a_e)).argmin()), A_e))
    return liste, {"points_forts": int(len(forts))}


def cout_famille(S, jm, A, alphas=ALPHAS):
    """Meilleur coût d'un point dans la famille d'un matériau : largeur et amplitude effectives à √TOLERANCE près.

    Un lobe effectif à `ALPHA_AILE` couvre aussi tous les lobes plus étroits de même A α²."""
    r = np.sqrt(TOLERANCE)
    a_e = alphas[jm]
    proche = np.abs(np.log(alphas / a_e)) <= np.log(r) + 1e-9
    etroit = (alphas < a_e) & (a_e <= ALPHA_AILE * r)
    meilleur = np.full(len(S["n"]), np.inf)
    for j in np.flatnonzero(proche | etroit):
        centre = A * (a_e / alphas[j]) ** 2 if alphas[j] < a_e and a_e <= ALPHA_AILE * r else A
        libre = S["qs"][:, j] / np.maximum(S["ss"][:, j, None], 1e-30)
        meilleur = np.minimum(meilleur, cout(S, j, np.clip(libre, centre / r, centre * r)))
    return meilleur


def unaires(S, liste):
    """Coût en nats de chaque point pour chaque matériau : 0,5 n log(C / C_min), comme E016."""
    C = np.stack([S["qq"].sum(1) if jm is None else cout_famille(S, jm, A) for jm, A in liste], 1)
    C = np.maximum(C, 1e-12)
    return 0.5 * S["n"][:, None] * np.log(C / C.min(1, keepdims=True))


def propager(p, normales, u, n, etiquettes):
    """Un point sans préférence nette prend le matériau de l'ancre la plus proche le long de la surface (E023).

    Une ancre est un point dont le meilleur matériau coûte au moins `MARGE` de moins, en log, que le suivant, et
    dont la coupe est d'accord. La coupe seule tranche les zones sans ancre par la longueur de frontière, ce qui
    revient à un tirage arbitraire loin du reflet.
    """
    from scipy.sparse.csgraph import dijkstra

    lr = u / np.maximum(0.5 * n[:, None], 1e-9)
    tri = np.sort(lr, 1)
    ancres = (n > 0) & (tri[:, 1] - tri[:, 0] >= MARGE) & (lr.argmin(1) == etiquettes)
    if not ancres.any():
        return etiquettes, ancres
    graphe = aj.graphe_voisins(p, chaine.VOISINS, normales).tocsr()
    i, j = graphe.nonzero()
    graphe.data[:] = np.linalg.norm(p[i] - p[j], axis=1)
    _, _, source = dijkstra(graphe, indices=np.flatnonzero(ancres), min_only=True, return_predecessors=True)
    sortie = etiquettes.copy()
    trouve = source >= 0
    sortie[trouve] = etiquettes[source[trouve]]
    return sortie, ancres


def ancres_par_materiau(u, n):
    """Pour chaque matériau, nombre de points qui le préfèrent d'au moins `MARGE` (log du rapport des coûts)."""
    lr = u / np.maximum(0.5 * n[:, None], 1e-9)
    if lr.shape[1] == 1:
        return np.array([int((n > 0).sum())])
    tri = np.sort(lr, 1)
    nette = (n > 0) & (tri[:, 1] - tri[:, 0] >= MARGE)
    return np.bincount(lr.argmin(1)[nette], minlength=lr.shape[1])


def choisir_par_ancres(u, n):
    """Retire un à un le matériau qui a le moins d'ancres, tant qu'il en a moins de `ANCRES_MINI`."""
    gardes = list(range(u.shape[1]))
    while len(gardes) > 1:
        a = ancres_par_materiau(u[:, gardes], n)
        if a.min() >= ANCRES_MINI:
            break
        gardes.pop(int(a.argmin()))
    return gardes


def segmenter(d, lam=LAM, seuil=SEUIL, alphas=ALPHAS):
    """Étiquette de chaque point de `d["p"]`, nombre de matériaux décidé par l'énergie, jamais donné."""
    S = statistiques(d, alphas)
    liste, info = candidats(S, alphas)
    u = unaires(S, liste)
    graphe = aj.graphe_voisins(d["p"], chaine.VOISINS, d["n"])
    if len(liste) == 1:
        return {"etiquettes": np.zeros(len(u), int), "k": 1, "materiaux": [], **info}
    if NOMBRE == "energie":
        chemin = chaine.chemin_d_elagage(u, graphe, lam, 0.5 * np.median(S["n"][S["n"] > 0]))
        retraits = [c[2] for c in chemin[1:]]
        trop_chers = [k for k, x in enumerate(retraits) if x >= seuil]
        gardes, etiquettes, _ = chemin[trop_chers[0] if trop_chers else len(chemin) - 1]
    else:
        gardes, retraits = choisir_par_ancres(u, S["n"]), []
        etiquettes = aj.couper(u[:, gardes], graphe, lam) if len(gardes) > 1 else np.zeros(len(u), int)
        info["ancres_par_materiau"] = ancres_par_materiau(u[:, gardes], S["n"]).tolist()
    ancres = None
    if PROPAGER and len(gardes) > 1:
        etiquettes, ancres = propager(d["p"], d["n"], u[:, gardes], S["n"], etiquettes)
    etiquettes = np.unique(etiquettes, return_inverse=True)[1]
    materiaux = [{"alpha": None if liste[g][0] is None else round(float(alphas[liste[g][0]]), 4),
                  "amplitude": np.round(liste[g][1], 4).tolist()} for g in gardes]
    return {"etiquettes": etiquettes, "k": len(gardes), "materiaux": materiaux, "candidats": len(liste), "_S": S, "_u": u,
            "ancres": None if ancres is None else int(ancres.sum()), "_ancres": ancres,
            "retraits": np.round(retraits, 4).tolist(), **info}


def reel(noms, n_points=6000, methode="e027"):
    """E027 sur des objets réels de MARTINE, réglages figés. Vérité : l'objet d'origine (plusieurs objets réunis) ou
    la vérité de `moka_pot` (`etape_c.verite_moka`). Sinon, seul le nombre de matériaux est rapporté."""
    from matseg import etape_c

    d, tous, vus, poses = etape_c.charger_noms(noms, n_points)
    normales = np.concatenate([np.asarray(t["normales"])[tires] for t, tires in poses]).astype(np.float64)
    entree = {"point": np.flatnonzero(vus)[d["i"]], "pose": d["obs_pose"], "m": (d["m"] * ECHELLE_RVB).astype(np.float32),
              "l": d["l"], "v": d["v"], "lv": d["lv"], "drapeaux": d["drapeaux"], "p": tous, "n": normales}
    if methode == "e027":
        r = segmenter(entree)
    else:
        from matseg import pics_locaux, pics_verifies
        r = (pics_verifies if methode == "e024" else pics_locaux).segmenter(entree)
        r.setdefault("materiaux", r.get("alpha"))
    e = r.pop("etiquettes")
    bornes = np.cumsum([0] + [len(p[1]) for p in poses])
    sortie = {"objets": list(noms), "methode": methode, "k": r["k"], "materiaux": r["materiaux"], "ancres_par_materiau": r.get("ancres_par_materiau"),
              "par_objet": {nom: np.bincount(e[bornes[j]:bornes[j + 1]], minlength=r["k"]).tolist() for j, nom in enumerate(noms)}}
    if len(noms) > 1:
        sortie["ari_objets"] = round(aj.ari(np.repeat(np.arange(len(noms)), np.diff(bornes)), e), 4)
    if list(noms) == ["moka_pot_d8"]:
        note = etape_c.verite_moka(tous)
        sortie["verite_moka"] = etape_c.VERITE_MOKA
        sortie["ari_annotation_plastique_metal"] = round(aj.ari(note[note >= 0], e[note >= 0]), 4)
        sortie["par_annotation"] = {nom: np.bincount(e[note == v], minlength=r["k"]).tolist() for v, nom in ((0, "metal"), (1, "plastique"))}
    return sortie, e, poses, bornes


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("noms", nargs="+", help="sphere_lambertian, sphere_specular, rock_d8, moka_pot_d8, lego_d8 : traités ensemble")
    ap.add_argument("--points", type=int, default=6000)
    ap.add_argument("--sortie", type=Path, default=Path("runs/E028_reel"))
    ap.add_argument("--methode", default="e027", choices=["e027", "e024", "e023"])
    from matseg import etape_c
    etape_c.option_verite(ap)
    a = ap.parse_args()
    etape_c.choisir_verite(a)
    a.sortie.mkdir(parents=True, exist_ok=True)
    resultat, e, poses, bornes = reel(a.noms, a.points, a.methode)
    cle = a.methode + "_" + "+".join(a.noms)
    (a.sortie / f"{cle}.json").write_text(json.dumps(resultat, indent=1, ensure_ascii=False), encoding="utf-8")
    np.save(a.sortie / f"{cle}_etiquettes.npy", e)
    from matseg import etape_c
    etape_c.tracer(a.noms, poses, e, [e[bornes[j]:bornes[j + 1]] for j in range(len(a.noms))], a.sortie / f"{cle}.png")
    print(json.dumps(resultat, ensure_ascii=False))
