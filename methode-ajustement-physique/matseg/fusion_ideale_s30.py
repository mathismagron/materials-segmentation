"""E079. Sursegmentation sur une vue puis borne de la fusion parfaite.

Production et notation sont séparées. `produire` écrit les partitions figées sans lire les
matières. `noter` lit ensuite les partitions et la vérité. Fiche dans TRACKER.md (E079).
"""
import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from matseg import courbes_s29 as cs
from matseg import trame_s29 as ts
from matseg.echelle import ECHELLE_RVB
from matseg.evaluer_s28 import score
from matseg.ajustement import ari
from matseg.mesures import OMBRE, SATURE

SORTIE = Path("runs/E079")
GRAINES = (7901, 7902, 7903)
GRAINE_FORME = 7904
N_POINTS = 40000
ITERATIONS = 10
TAILLES = {"plaque": (1., 2., 4.), "surface": (2., 4., 8.)}
TOLERANCES = (.25, .50, 1.)
DECOUPAGES = {
    "grille": (),
    "position": (),
    "rvb": ("rvb",),
    "diffus": ("diffus",),
    "mediane": ("mediane",),
    "geo_led": ("normale", "led"),
    "combinaison": ("mediane", "normale", "led"),
}
ALPHAS_3 = (.08, .18, .34)
COULEURS_3 = np.array([[.045, .12, .32], [.84, .43, .14], [.20, .60, .25]])
FRACTIONS = (.003, .01, .03, .10)
# Origine de la grille décalée d'une fraction fixe du côté. Sans ce décalage, la limite u = 0
# des plaques tombe exactement sur une ligne de la grille et la borne devient triviale.
DECALAGE = .37


# ---------------------------------------------------------------- scènes

def peintures_plaque():
    return ("A", "B", "gris", "A2", "C", "D")


def configurations_plaque():
    for dome, pas, angle, rotation, graine in product(ts.DOMES, (.25, .50), (2, 7), (0, 1), GRAINES):
        for v in peintures_plaque():
            yield ("plaque", f"{dome}_{pas}_{angle}_{rotation}", v, graine)


def configurations_surface():
    for forme, graine in product(cs.FORMES, GRAINES):
        for v in ("A", "B", "gris", "A2", "C", "D"):
            yield ("surface", f"{forme}_deux", v, graine)
        for inclusion, f in product(("mat", "brillant"), FRACTIONS):
            for v in ("A", "B", "gris"):
                yield ("surface", f"{forme}_{inclusion}_{f}", v, graine)
        for v in ("croise", "gris"):
            yield ("surface", f"{forme}_trois", v, graine)


def configurations():
    yield from configurations_plaque()
    yield from configurations_surface()


def cle(c):
    return "/".join((c[0], c[1], f"{c[2]}_{c[3]}"))


def scene_plaque(nom, v, graine):
    """Image de la plaque mixte d'E074, une valeur par pixel et par LED."""
    dome, pas, angle, rotation = nom.split("_")
    pas, angle, rotation = float(pas), int(angle), int(rotation)
    d = ts.dispositifs(dome)
    albedo = None
    if v in ("C", "D"):
        limite = 0. if v == "C" else 2.
        albedo = lambda u, _v: np.where(u >= limite, .72, .08)
    m = ts.rendu(pas, rotation, angle, "mixte", d, v, graine, albedo=albedo)
    u, _ = ts.grille(pas, rotation)
    h, w = u.shape
    ligne, colonne = np.mgrid[:h, :w]
    p = np.column_stack((colonne.ravel()*pas, ligne.ravel()*pas, np.zeros(h*w)))
    idx = np.arange(h*w).reshape(h, w)
    aretes = np.vstack((np.column_stack((idx[:, :-1].ravel(), idx[:, 1:].ravel())),
                        np.column_stack((idx[:-1].ravel(), idx[1:].ravel()))))
    mesures = m.reshape(h*w, -1, 1)  # point, LED, canal
    l = np.broadcast_to(d, (h*w, *d.shape))
    normale = np.tile([0., 0., 1.], (h*w, 1))  # normale de référence du plan sans relief
    # Plaque lambertienne sans reflet : seule la condition sur le cosinus s'applique.
    valide = np.ones(mesures.shape[:2], bool)
    loin = (l @ np.array([0., 0., 1.])) > .25
    y = ts.cible(u, "mixte").ravel()
    return dict(p=p, aretes=aretes, mesures=mesures, l=l, normale=normale, valide=valide,
                loin=loin, y=y, n_total=h*w)


def matieres_surface(p, nom):
    """Étiquette de matière par point et rugosité associée."""
    forme, famille = nom.split("_", 1)
    c = cs.FORMES[forme]
    if famille == "deux":
        y = cs.references(p, 2)
        return y, np.array([.08, .34])[y]
    if famille == "trois":
        theta = np.arctan2(p[:, 1], p[:, 0])
        y = (np.floor((theta+np.pi)/(2*np.pi/3)).astype(int)) % 3
        return y, np.array(ALPHAS_3)[y]
    inclusion, f = famille.split("_")
    centre = np.array([6., -9., 36*c[0]+81*c[1]])
    rang = np.argsort(np.linalg.norm(p-centre, axis=1))
    y = np.zeros(len(p), int)
    y[rang[:round(float(f)*len(p))]] = 1
    a = {"mat": .34, "brillant": .08}
    fond = "brillant" if inclusion == "mat" else "mat"
    return y, np.where(y == 1, a[inclusion], a[fond])


def couleur_surface(p, nom, v):
    if v == "C":
        return np.array([[.045, .12, .32], [.84, .43, .14]])[cs.references(p, 2)]
    if v == "D":
        zone = (p[:, 0]-3. + 8*np.cos(p[:, 1]/14) > 0).astype(int)
        return np.array([[.045, .12, .32], [.84, .43, .14]])[zone]
    if v == "croise":
        theta = np.arctan2(p[:, 1], p[:, 0])
        zone = (np.floor((theta+np.pi+np.pi/3)/(2*np.pi/3)).astype(int)) % 3
        return COULEURS_3[zone]
    return cs.peinture(p, v)


def camera_seule():
    elevation, azimut = np.radians(70.), .6
    return cs.disposition(np.array([azimut]), np.array([np.sin(elevation)]))


def scene_surface(nom, v, graine):
    forme = nom.split("_")[0]
    c = cs.FORMES[forme]
    geo = cs.geometrie(c, "large", N_POINTS, GRAINE_FORME, camera_led=camera_seule())
    p_tous = geo[0]["points"]
    y_tous, alpha = matieres_surface(p_tous, nom)
    t = cs.rendre_alpha(geo, alpha, "large", v, graine, couleur=couleur_surface(p_tous, nom, v))
    i = t["obs_point"]
    vus = np.unique(i)
    assert np.array_equal(vus, i), "une seule caméra, une ligne par point vu"
    p = p_tous[vus]
    k = min(8, len(p)-1)
    _, voisins = cKDTree(p).query(p, k+1)
    aretes = np.column_stack((np.repeat(np.arange(len(p)), k), voisins[:, 1:].ravel()))
    aretes = np.unique(np.sort(aretes, 1), axis=0)
    mesures = t["rvb_E"]*ECHELLE_RVB  # point, LED, canal
    drapeaux = t["drapeaux"]
    valide = drapeaux == 0
    normale = t["normales"][vus]
    l = t["l"].astype(float)
    nh = t["nh"]
    nl = np.einsum("plc,pc->pl", l, normale)
    loin = (nl > .25) & (nh < np.cos(np.radians(22)))
    return dict(p=p, aretes=aretes, mesures=mesures, l=l, normale=normale, valide=valide,
                loin=loin, y=y_tous[vus], ids=vus, n_total=len(p_tous),
                sature=float((drapeaux & SATURE != 0).mean()), ombre=float((drapeaux & OMBRE != 0).mean()))


def scene(c):
    return (scene_plaque if c[0] == "plaque" else scene_surface)(*c[1:])


# ---------------------------------------------------------------- descripteurs

def descripteurs(s):
    """Familles de descripteurs par point. Les manquants sont pris au point mesuré le plus proche."""
    m, valide, loin, normale, l = s["mesures"], s["valide"], s["loin"], s["normale"], s["l"]
    nl = np.einsum("plc,pc->pl", l, normale)
    ok = valide & loin
    compte = ok.sum(1)
    manque = compte < 3
    with np.errstate(invalid="ignore", divide="ignore"):
        rvb = np.where(valide[..., None], m, np.nan)
        moyenne = np.nanmean(rvb, 1)
        rapport = np.where(ok[..., None], np.pi*m/np.where(nl > 0, nl, 1)[..., None], np.nan)
        mediane = np.nanmedian(rapport, 1)
        c = np.where(ok, nl, 0)[..., None]
        diffus = np.pi*(m*c).sum(1)/(c**2).sum(1)
    familles = {"rvb": moyenne, "mediane": mediane, "diffus": diffus}
    for nom in ("mediane", "diffus"):
        familles[nom][manque] = np.nan
    for nom, x in familles.items():
        vu = np.isfinite(x).all(1)
        if not vu.all():
            x[~vu] = x[vu][cKDTree(s["p"][vu]).query(s["p"][~vu])[1]]
    lum = m.mean(2)
    familles["led"] = lum/np.maximum(np.linalg.norm(lum, axis=1, keepdims=True), 1e-12)
    familles["normale"] = normale
    info = dict(manquants=float(manque.mean()), appuis_median=float(np.median(compte)))
    return familles, info


# ---------------------------------------------------------------- découpage

def grille(p, taille):
    cellule = np.floor(p[:, :2]/taille + DECALAGE).astype(int)
    return np.unique(cellule, axis=0, return_inverse=True)[1].ravel()


def compact(p, familles, taille):
    """k-moyennes compactes de type SLIC sur des points. Centres initiaux sur la grille."""
    poids = []
    blocs = [p/taille]
    actives = [f for f in familles if np.var(familles[f], 0).sum() > 0]
    for f in actives:
        x = familles[f]
        blocs.append(x/np.sqrt(np.var(x, 0).sum()*len(actives)))
    x = np.hstack(blocs)
    z = grille(p, taille)
    for _ in range(ITERATIONS):
        n = np.bincount(z)
        garde = n > 0
        centres = np.stack([np.bincount(z, weights=x[:, j]) for j in range(x.shape[1])], 1)[garde]/n[garde, None]
        k = min(9, len(centres))
        _, proches = cKDTree(centres[:, :3]).query(x[:, :3], k)
        proches = proches.reshape(len(x), k)
        d = ((x[:, None]-centres[proches])**2).sum(-1)
        z = proches[np.arange(len(x)), d.argmin(1)]
    return z


def connexes(z, aretes):
    """Une région par composante connexe, petites régions conservées."""
    a, b = aretes.T
    meme = z[a] == z[b]
    g = coo_matrix((np.ones(meme.sum()), (a[meme], b[meme])), shape=(len(z),)*2)
    return connected_components(g, directed=False)[1]


def decouper(s, familles, methode, taille):
    debut = time.perf_counter()
    if methode == "grille":
        z = grille(s["p"], taille)
    else:
        z = compact(s["p"], {f: familles[f] for f in DECOUPAGES[methode]}, taille)
    z = connexes(z, s["aretes"])
    return z, time.perf_counter()-debut


def produire_un(c):
    f = SORTIE/(cle(c)+".npz")
    if f.exists():
        return
    s = scene(c)
    familles, info = descripteurs(s)
    regions, durees = {}, {}
    for methode, taille in product(DECOUPAGES, TAILLES[c[0]]):
        z, duree = decouper(s, familles, methode, taille)
        regions[f"{methode}_{taille:g}"] = z.astype("i4")
        durees[f"{methode}_{taille:g}"] = duree
    info.update(durees=durees, points=len(s["p"]), total=s["n_total"],
                **{k: s[k] for k in ("sature", "ombre") if k in s})
    f.parent.mkdir(parents=True, exist_ok=True)
    ids = s.get("ids", np.arange(len(s["p"])))
    np.savez_compressed(f, p=s["p"].astype("f4"), ids=ids.astype("i4"), aretes=s["aretes"].astype("i4"),
                        info=json.dumps(info), **regions)


def produire(travailleurs=4):
    cas = list(configurations())
    with ProcessPoolExecutor(travailleurs) as ex:
        for k, _ in enumerate(ex.map(produire_un, cas, chunksize=4)):
            if k % 50 == 0:
                print(k, "/", len(cas), flush=True)


# ---------------------------------------------------------------- notation

def borne(y, z):
    """A_max, aire juste au mieux si chaque région garde une étiquette unique."""
    t = np.zeros((z.max()+1, y.max()+1))
    np.add.at(t, (z, y), 1)
    return t, float(t.max(1).sum()/t.sum())


def rappel_limites(p, aretes, y, z, tolerances=TOLERANCES):
    a, b = aretes.T
    vrai = (p[a]+p[b])[y[a] != y[b]]/2
    pred = (p[a]+p[b])[z[a] != z[b]]/2
    if len(vrai) == 0:
        return {f"{t:g}": None for t in tolerances}
    if len(pred) == 0:
        return {f"{t:g}": 0. for t in tolerances}
    d = cKDTree(pred).query(vrai)[0]
    return {f"{t:g}": float((d <= t+1e-9).mean()) for t in tolerances}


def noter_partition(p, aretes, y, z):
    t, amax = borne(y, z)
    majorite = t.argmax(1)
    carte = majorite[z]
    n_mat = y.max()+1
    inter = np.bincount(y[carte == y], minlength=n_mat)
    vrais = np.bincount(y, minlength=n_mat)
    predits = np.bincount(carte, minlength=n_mat)
    iou = inter/np.maximum(vrais+predits-inter, 1)
    mixtes = (t > 0).sum(1) > 1
    tailles = t.sum(1)
    sc = score(y, np.unique(carte, return_inverse=True)[1])
    return dict(
        a_max=amax, regions=int(len(t)),
        taille_mediane=float(np.median(tailles)), taille_p10=float(np.percentile(tailles, 10)),
        taille_p90=float(np.percentile(tailles, 90)),
        mixtes=float(mixtes.mean()), aire_mixte=float(tailles[mixtes].sum()/tailles.sum()),
        iou=iou.tolist(), rappel=(inter/np.maximum(vrais, 1)).tolist(),
        fragments=np.bincount(majorite, minlength=n_mat).tolist(),
        miou_sym=sc["miou_sym"], ari=ari(y, carte),
        limites_carte=rappel_limites(p, aretes, y, carte),
        limites_partition=rappel_limites(p, aretes, y, z))


def verite(c, ids):
    if c[0] == "plaque":
        dome, pas, angle, rotation = c[1].split("_")
        u, _ = ts.grille(float(pas), int(rotation))
        return ts.cible(u, "mixte").ravel()
    forme = c[1].split("_")[0]
    p_tous, _ = cs.forme(cs.FORMES[forme], N_POINTS, GRAINE_FORME)
    y_tous, _ = matieres_surface(p_tous, c[1])
    return y_tous[ids]


def noter_un(c):
    with np.load(SORTIE/(cle(c)+".npz")) as r:
        p, aretes = r["p"].astype(float), r["aretes"]
        info = json.loads(str(r["info"]))
        y = verite(c, r["ids"])
        notes = {k: noter_partition(p, aretes, y, r[k]) for k in r.files if k not in ("p", "ids", "aretes", "info")}
    for k, n in notes.items():
        n["duree"] = info["durees"][k]
    return cle(c), dict(info={k: v for k, v in info.items() if k != "durees"}, notes=notes,
                        sans_avis=1-info["points"]/info["total"])


def noter(travailleurs=4):
    cas = list(configurations())
    with ProcessPoolExecutor(travailleurs) as ex:
        bilan = dict(ex.map(noter_un, cas, chunksize=4))
    (SORTIE/"bilan.json").write_text(json.dumps(bilan, allow_nan=False), encoding="utf-8")


# ---------------------------------------------------------------- synthèse

def conserve(n):
    """Critère fixé avant calcul pour une acquisition."""
    return n["a_max"] >= .97 and n["limites_carte"]["0.5"] >= .90 and min(n["rappel"]) >= .50


def famille(c):
    if c[0] == "plaque":
        return f"plaque_{c[2]}"
    nom = c[1].split("_", 1)[1]
    if nom in ("deux", "trois"):
        return f"{nom}_{c[2]}"
    inclusion, f = nom.split("_")
    return f"inclusion_{inclusion}_{f}_{c[2]}"


def synthese():
    """Une ligne par famille, découpage et taille. Une configuration est conservée si
    toutes ses acquisitions (graines) passent le critère."""
    bilan = json.loads((SORTIE/"bilan.json").read_text(encoding="utf-8"))
    groupes = {}
    for c in configurations():
        b = bilan[cle(c)]
        config = (c[0], c[1], c[2])
        for k, n in b["notes"].items():
            groupes.setdefault((famille(c), k), {}).setdefault(config, []).append(n)
    lignes = []
    for (fam, k), configs in sorted(groupes.items()):
        ns = [n for v in configs.values() for n in v]
        def moy(f):
            return float(np.mean([f(n) for n in ns]))
        lignes.append(dict(
            famille=fam, decoupage=k.rsplit("_", 1)[0], taille=float(k.rsplit("_", 1)[1]),
            acquisitions=len(ns), configurations=len(configs),
            conservees=sum(all(conserve(n) for n in v) for v in configs.values()),
            a_max=moy(lambda n: n["a_max"]), a_max_min=float(min(n["a_max"] for n in ns)),
            rappel_min=moy(lambda n: min(n["rappel"])), iou_min=moy(lambda n: min(n["iou"])),
            limites_025=moy(lambda n: n["limites_carte"]["0.25"]),
            limites_05=moy(lambda n: n["limites_carte"]["0.5"]),
            limites_1=moy(lambda n: n["limites_carte"]["1"]),
            limites_partition_05=moy(lambda n: n["limites_partition"]["0.5"]),
            miou_sym=moy(lambda n: n["miou_sym"]), ari=moy(lambda n: n["ari"]),
            mixtes=moy(lambda n: n["mixtes"]), aire_mixte=moy(lambda n: n["aire_mixte"]),
            fragments=[float(x) for x in np.mean([n["fragments"] for n in ns], 0)],
            regions=moy(lambda n: n["regions"]), taille_mediane=moy(lambda n: n["taille_mediane"]),
            taille_p10=moy(lambda n: n["taille_p10"]), taille_p90=moy(lambda n: n["taille_p90"]),
            duree=moy(lambda n: n["duree"])))
    (SORTIE/"synthese.json").write_text(json.dumps(lignes, indent=1, allow_nan=False), encoding="utf-8")
    return lignes


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter", "synthese"))
    ap.add_argument("--travailleurs", type=int, default=4)
    a = ap.parse_args()
    if a.action == "synthese":
        synthese()
    else:
        (produire if a.action == "predire" else noter)(a.travailleurs)
