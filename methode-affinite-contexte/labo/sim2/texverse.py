"""Chaussures modernes faites de vraies pièces, prises dans TexVerse (Hugging Face, modèles de Sketchfab sous CC BY ou CC0).

python -m labo.sim2.texverse choisir <liste.json> [--meta metadata.json]     lit les titres et les licences, puis l'en-tête de chaque .glb
python -m labo.sim2.texverse copier <liste.json> <dossier> [--tout]          télécharge, met debout, soude, mesure, et écrit <dossier>/modeles.json
python -m labo.sim2.texverse planche <dossier> <sortie.jpg> [--par 12]       couleur d'origine, puis une couleur par pièce sous trois angles

`choisir` rend tous les candidats. `copier` ne garde que ceux dont `texverse.json` donne les rôles, écrits à la main après avoir regardé une planche. Avec `--tout`,
il prend tous les candidats et nomme chaque pièce par son emplacement : c'est la planche qui sert à écrire les rôles.

`texverse.json`, par modèle : `genre`, `roles` (emplacement : rôle, ou `a_retirer`), et au besoin :
- `redresser` : [axe, degrés] à la suite, avant tout le reste
- `poser` : chaussure penchée à remettre à plat
- `tourner` : degrés autour de la verticale, quand la pointe est du mauvais côté
- `cote` : quelle chaussure d'une paire, -1 ou 1
Deux emplacements au même rôle suffixé (`garant:1`) font une seule pièce. Sans suffixe, ils restent deux pièces. `empeigne/semelle` : dans cet emplacement, les
morceaux posés au sol prennent le second rôle. `ecarter` dit pourquoi un candidat n'est pas pris.
"""

import argparse
import json
import math
import os
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

DEPOT, DEPOT_1K = "YiboZhang2001/TexVerse", "YiboZhang2001/TexVerse-1K"
LICENCES = {"CC Attribution": "CC-BY-4.0", "CC0 Public Domain": "CC0-1.0"}
CHAUSSURE = re.compile(r"\b(sneakers?|trainers?|running|shoes?|boots?|sandals?|footwear|jordans?|air ?max|air ?force|airforce|yeezy|nike|adidas|puma|converse|vans|new balance|asics|loafers?|"
                       r"moccasins?|slippers?|clogs?|cleats?|zapat\w*|tenis|chaussures?|schuhe?|scarpe|heels?|dunk|hoka|salomon|timberland|martens|crocs?|kicks|high ?tops?)\b", re.I)
INTERDIT = re.compile(r"reebok|\bnano\b", re.I)  # l'objet de test est une Reebok Nano X4 : aucune copie n'entre, même sous un autre titre (voir `ecarter` de la table)
AUTRE = re.compile(r"puss.in|\brunning (?!shoe)|\brunning$|character|\bman\b|woman|girl|store|display|\brack\b|\broom\b|house|collection|\bpack\b|robot|skate ?board|t-shirt|hoodie|jacket|"
                   r"air ?force one|\brally|turkish|polish|commander|cabinet|dresser|laundry|hanger|glove|backpack|table\b|buckle|unboxing", re.I)
LONGUEUR = 290.0  # mm, longueur des chaussures en cache
FACES = (60_000, 250_000)
TABLE = Path(__file__).with_suffix(".json")


def table():
    return json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.exists() else {"modeles": {}, "ecarter": {}}


def roles_permis():
    from labo.sim2.chaussures import TABLE as C

    return set(C["matieres_par_role"]) | {"a_retirer"}


# --- choix

def est_candidat(m):
    """Une chaussure libre d'après son titre, ses étiquettes et sa description."""
    titre = re.sub(r"[_\-]+", " ", m.get("name") or "")
    tout = " ".join([titre, m.get("description") or "", *map(str, m.get("tags") or [])])
    return bool(m.get("license") in LICENCES and CHAUSSURE.search(titre) and not AUTRE.search(titre) and not INTERDIT.search(tout) and 2500 <= (m.get("faceCount") or 0) <= 500_000)


def choisir(a):
    from labo.sim2.modeles import exclus
    from labo.sim2.pieces import emplacements, entete

    if a.meta is None:
        from huggingface_hub import hf_hub_download
        a.meta = hf_hub_download(DEPOT, "metadata.json", repo_type="dataset")
    hors = exclus()
    fiches = json.loads(Path(a.meta).read_text(encoding="utf-8"))
    bons = {}
    for u, m in fiches.items():
        chemin = [p for p in m.get("glb_paths") or [] if "/glbs_1k/" in p]
        if chemin and u not in hors and est_candidat(m):
            bons[u] = {"titre": m["name"].strip(), "auteur": m.get("user_display") or m.get("user"), "page": f"https://sketchfab.com/3d-models/{u}", "licence": LICENCES[m["license"]],
                       "chemin": chemin[0], "faces": m["faceCount"]}
    print(len(fiches), "fiches,", len(bons), "chaussures libres d'après le titre", flush=True)
    del fiches

    def un(u):
        try:
            g, octets = entete(f"https://huggingface.co/datasets/{DEPOT_1K}/resolve/main/{bons[u]['chemin']}", {})
            return u, emplacements(g) if g else [], octets
        except Exception:
            return u, None, 0

    with ThreadPoolExecutor(16) as ex:
        lus = list(ex.map(un, sorted(bons)))
    gardes = {u: {**bons[u], "octets": o, "entete": e} for u, e, o in lus if e and 4 <= len(e) <= 60}
    a.liste.write_text(json.dumps(gardes, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(gardes), "à 4 matières ou plus,", sum(e is None for _, e, _ in lus), "erreurs,", round(sum(m["octets"] for m in gardes.values()) / 1e9, 2), "Go", flush=True)


# --- lecture

def _teinte(mat, uv):
    """Couleur sRVB de chaque face, lue au centre de la face."""
    f = getattr(mat, "baseColorFactor", None)
    c = np.ones(3) if f is None else np.asarray(f, float)[:3] / (255 if np.asarray(f).dtype.kind in "ui" else 1)
    im = getattr(mat, "baseColorTexture", None)
    if im is None or not np.isfinite(uv).all():
        return np.broadcast_to(np.clip(c, 0, 1) ** (1 / 2.2), (len(uv), 3)).copy()
    im = im.convert("RGB")
    im = np.asarray(im.resize((min(im.width, 512), min(im.height, 512))), float) / 255
    x, y = uv.mean(1).T
    p = im[((1 - y % 1) * im.shape[0]).astype(int) % im.shape[0], ((x % 1) * im.shape[1]).astype(int) % im.shape[1]]
    return np.clip(p ** 2.2 * c, 0, 1) ** (1 / 2.2)


def lire(chemin):
    """Sommets, normales de l'auteur, faces, uv par coin, emplacement par face, noms des emplacements et leurs matières. Axe Z vers le haut."""
    import trimesh

    scene = trimesh.load(chemin, force="scene", process=False)
    V, N, F, U, S, noms, mats, decal = [], [], [], [], [], {}, [], 0
    for noeud in scene.graph.nodes_geometry:
        T, nom = scene.graph[noeud]
        g = scene.geometry[nom]
        if not hasattr(g, "faces") or not len(g.faces):
            continue
        n = np.asarray(g.vertex_normals, float) @ np.linalg.pinv(T[:3, :3])
        f = np.asarray(g.faces)
        uv = getattr(g.visual, "uv", None)
        uv = np.full((len(g.vertices), 2), np.nan) if uv is None or len(uv) != len(g.vertices) else np.asarray(uv, float)
        mat = getattr(g.visual, "material", None)
        cle = str(getattr(mat, "name", None) or "") or f"sans_nom_{len(noms)}"
        if cle not in noms:
            noms[cle] = len(noms)
            mats.append(mat)
        V.append(trimesh.transform_points(np.asarray(g.vertices, float), T)), N.append(n), F.append(f + decal), U.append(uv[f]), S.append(np.full(len(f), noms[cle]))
        decal += len(g.vertices)
    tourne = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])  # glTF a l'axe Y vers le haut
    return np.vstack(V) @ tourne, np.vstack(N) @ tourne, np.vstack(F), np.concatenate(U), np.concatenate(S), list(noms), mats


# --- mise en forme

def _composantes(f, n):
    e = np.concatenate([f[:, :2], f[:, 1:]])
    return connected_components(sp.coo_matrix((np.ones(len(e)), e.T), (n, n)), directed=False)[1][f[:, 0]]


def _aires(v, f):
    return np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2


def _cles(*colonnes):
    """Un numéro par ligne distincte de colonnes entières. Bien plus rapide que `np.unique(axis=0)`."""
    k = np.zeros(len(colonnes[0]), np.int64)
    for c in colonnes:
        c = np.unique(c, return_inverse=True)[1]
        k = np.unique(k * (int(c.max()) + 1) + c, return_inverse=True)[1]
    return k


def souder(v, f, cle, pas):
    """Une seule fois chaque point d'une même pièce. Rend l'indice soudé de chaque coin et les points."""
    j = _cles(np.repeat(cle, 3), *np.round(v[f.ravel()] / pas).astype(np.int64).T)
    k = np.bincount(j)
    return np.stack([np.bincount(j, v[f.ravel(), i]) / k for i in range(3)], 1), j.reshape(-1, 3)


def separer(v, f, cote=None):
    """Faces d'une seule chaussure quand le modèle est une paire : un plan vertical qui ne coupe aucun morceau et laisse deux moitiés d'aires proches. Sinon toutes les faces."""
    w, g = souder(v, f, np.zeros(len(f), int), np.ptp(v, axis=0).max() * 1e-5)
    c = _composantes(g, len(w))
    aire = np.bincount(c, _aires(v, f), c.max() + 1)
    mieux = (0.0, None)
    for t in np.radians(np.arange(0, 180, 5)):
        p = (v[:, 0] * math.cos(t) + v[:, 1] * math.sin(t))[f]
        lo, hi = np.full(len(aire), np.inf), np.full(len(aire), -np.inf)
        np.minimum.at(lo, c, p.min(1)), np.maximum.at(hi, c, p.max(1))
        lo, hi = np.where(aire > 0, lo, np.inf), np.where(aire > 0, hi, -np.inf)
        o = np.argsort(lo)
        fin, somme = np.maximum.accumulate(hi[o]), np.cumsum(aire[o])
        vide = (lo[o][1:] - fin[:-1]) / (fin[-1] - lo[o][0])
        part = somme[:-1] / somme[-1]
        ok = (vide > 0) & (part > 0.35) & (part < 0.65) & np.isfinite(vide)
        if ok.any() and np.where(ok, vide, 0).max() > mieux[0]:
            k = int(np.where(ok, vide, 0).argmax())
            gauche = np.zeros(len(aire), bool)
            gauche[o[:k + 1]] = True
            mieux = (float(vide[k]), gauche if (cote < 0 if cote else part[k] >= 0.5) else ~gauche)
    return np.ones(len(f), bool) if mieux[1] is None else mieux[1][c]


def _tour(axe, degres):
    a, b = [(1, 2), (2, 0), (0, 1)]["xyz".index(axe)]
    R, c, s = np.eye(3), math.cos(math.radians(degres)), math.sin(math.radians(degres))
    R[a, a], R[a, b], R[b, a], R[b, b] = c, -s, s, c
    return R


def debout(v):
    """Rotation autour de la verticale : longueur le long de y (plus petit rectangle au sol), pointe vers +y (la cheville est la partie haute, côté talon)."""
    from scipy.spatial import ConvexHull

    p = v[:, :2]
    p = p[ConvexHull(p).vertices]
    t = np.radians(np.arange(0, 90, 0.5))
    l = np.stack([np.ptp(p @ np.stack([np.cos(t), np.sin(t)]), axis=0), np.ptp(p @ np.stack([-np.sin(t), np.cos(t)]), axis=0)])
    k = int(l.prod(0).argmin())
    R = _tour("z", -math.degrees(t[k]) + (90 if l[0, k] > l[1, k] else 0))
    w = v @ R.T
    haut = w[:, 2] > w[:, 2].min() + 0.75 * np.ptp(w[:, 2])
    return R if w[haut, 1].mean() < (w[:, 1].min() + w[:, 1].max()) / 2 else _tour("z", 180) @ R


def au_sol(v):
    """Rotation qui repose à plat une chaussure penchée : la plus longue arête du dessous de son profil (talon et avant du pied) devient horizontale."""
    from scipy.spatial import ConvexHull

    p = v[:, 1:]
    p = p[ConvexHull(p).vertices]  # sens direct
    d = np.roll(p, -1, 0) - p
    dessous = d[:, 0] > 1.2 * np.abs(d[:, 1])  # arêtes du bas, à moins de 40 degrés
    k = int(np.where(dessous, np.linalg.norm(d, axis=1), 0).argmax())
    return _tour("x", -math.degrees(math.atan2(d[k, 1], d[k, 0])))


def projection(v, f, n_piece):
    """Coordonnées en mm par projection sur l'axe le plus proche de la normale, comme `usine.coordonnees`."""
    t = v[f]
    axe = np.abs(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])).argmax(1)
    autres = np.array([[1, 2], [0, 2], [0, 1]])[axe]
    return np.take_along_axis(t, np.repeat(autres[:, None], 3, 1), 2) + 37.0 * n_piece[:, None, None]


def uv_en_mm(v, f, uv, piece):
    """Dépliage de l'auteur remis en mm, îlot par îlot : l'étirement moyen de l'îlot est annulé dans les deux sens. Un îlot encore trop déformé, ou sans dépliage, prend la projection.
    Rend les coordonnées et la part d'aire qui garde le dépliage."""
    sortie = projection(v, f, piece)
    aire = _aires(v, f)
    fini = np.isfinite(uv).all((1, 2))
    x = np.where(fini[:, None, None], uv, 0.0)
    j = _cles(np.repeat(piece, 3), f.ravel(), *np.round(x.reshape(-1, 2) * 1e5).astype(np.int64).T)
    c = np.unique(_composantes(j.reshape(-1, 3), j.max() + 1), return_inverse=True)[1]
    a, b = v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]
    la = np.linalg.norm(a, axis=1).clip(1e-9)
    p = (a * b).sum(1) / la
    q = (2 * aire / la).clip(1e-9)
    d1, d2 = x[:, 1] - x[:, 0], x[:, 2] - x[:, 0]
    g1 = d1 / la[:, None]                            # dérivées de uv le long de deux directions perpendiculaires de la face
    g2 = (d2 - g1 * p[:, None]) / q[:, None]
    H = g1[:, :, None] * g1[:, None] + g2[:, :, None] * g2[:, None]
    n = c.max() + 1
    A = np.bincount(c, aire, n).clip(1e-12)
    M = np.stack([np.bincount(c, aire * H[:, i, k], n) / A for i in (0, 1) for k in (0, 1)], 1).reshape(-1, 2, 2)
    w, Q = np.linalg.eigh(M)
    plat = w[:, 0] > 1e-9 * w[:, 1].clip(1e-12)
    R = np.einsum("nij,nj,nkj->nik", Q, 1 / np.sqrt(np.where(plat[:, None], w, 1.0)), Q)
    G = np.einsum("nij,njk,nlk->nil", R[c], H, R[c])
    s = np.sqrt(np.linalg.eigvalsh(G).clip(0))      # échelles locales, 1 et 1 pour un dépliage parfait
    juste = (s[:, 0] > 0.55) & (s[:, 1] < 1.7)
    bon = plat & (np.bincount(c, aire * juste, n) / A > 0.7) & (np.bincount(c, aire * ~fini, n) == 0)
    k = bon[c] & (s[:, 0] > 0.2)  # une face écrasée dans un bon îlot prend la projection
    y = np.einsum("nij,nkj->nki", R[c], x)
    sortie[k] = y[k] + 37.0 * piece[k][:, None, None]
    return sortie, float(aire[k].sum() / aire.sum())


def regard(v, f, rayons=90):
    """Faces touchées par des rayons venus de 40 directions, de 15 degrés sous l'horizon au zénith, et si le rayon arrive par le dos."""
    from affinite_contexte.lecture import Rayons

    c = (v.min(0) + v.max(0)) / 2
    w = ((v - c) * (100 / np.linalg.norm(v - c, axis=1).max())).astype(np.float32)
    R = Rayons(w, f.astype(np.int32), fils=1)
    X, Y = np.meshgrid(*[np.linspace(-100, 100, rayons)] * 2)
    I, D = [], []
    croix = np.cross(w[f[:, 1]] - w[f[:, 0]], w[f[:, 2]] - w[f[:, 0]])
    for k in range(40):
        z = min(-0.26 + 1.25 * (k + 0.5) / 40, 0.99)
        d = np.array([math.cos(k * 2.399963) * math.sqrt(1 - z * z), math.sin(k * 2.399963) * math.sqrt(1 - z * z), z])
        r = np.cross(d, [0, 0, 1.0])
        r /= np.linalg.norm(r)
        o = (X.ravel()[:, None] * r + Y.ravel()[:, None] * np.cross(d, r) + 250 * d).astype(np.float32)
        i, _ = R.premier(o, np.broadcast_to(-d, o.shape).astype(np.float32))
        i = i[i >= 0]
        I.append(i), D.append(croix[i] @ d < 0)
    return np.concatenate(I), np.concatenate(D)


def preparer(chemin, fiche=None):
    """Une chaussure debout de 290 mm, faite de pièces soudées. `fiche` vient de `texverse.json`. Sans elle, une pièce par emplacement, nommée par lui."""
    from affinite_contexte.maillages import accorder, orienter
    from labo.sim2.chaussures import aretes, fendre, normales

    fiche = fiche or {}
    v, n, f, uv, slot, noms, mats = lire(chemin)
    if not np.isfinite(v).all():
        raise ValueError("sommets invalides")
    roles = fiche.get("roles")
    if roles is not None and (perdus := set(noms) - set(roles)):
        raise ValueError(f"emplacements sans rôle : {sorted(perdus)}")
    role = [roles[x] if roles is not None else x for x in noms]
    g = np.array([r != "a_retirer" for r in role])[slot] & (_aires(v, f) > 1e-14 * np.ptp(v, axis=0).max() ** 2)
    f, uv, slot = f[g], uv[g], slot[g]
    for axe, degres in fiche.get("redresser", []):
        v, n = v @ _tour(axe, degres).T, n @ _tour(axe, degres).T
    g = separer(v, f, fiche.get("cote"))
    paire = not g.all()
    f, uv, slot = f[g], uv[g], slot[g]
    R = _tour("z", fiche.get("tourner", 0)) @ debout(v[np.unique(f)])
    if fiche.get("poser"):
        R = au_sol(v[np.unique(f)] @ R.T) @ R
    v, n = v @ R.T, n @ R.T
    u = v[np.unique(f)]
    v = (v - [(u[:, 0].min() + u[:, 0].max()) / 2, (u[:, 1].min() + u[:, 1].max()) / 2, u[:, 2].min()]) * (LONGUEUR / np.ptp(u[:, 1]))

    # Pièces : un emplacement, ou plusieurs qui partagent un rôle suffixé
    cles, noms_p = {}, []
    bas = np.zeros(len(f), bool)
    if roles is not None and any("/" in r for r in role):  # « empeigne/semelle » : les morceaux posés au sol prennent le second rôle
        w, h = souder(v, f, slot, 0.02)
        c = _composantes(h, len(w))
        z0, z1 = np.full(len(w), np.inf), np.full(len(w), -np.inf)
        np.minimum.at(z0, c, v[f, 2].min(1)), np.maximum.at(z1, c, v[f, 2].max(1))
        bas = (z0 < 0.06 * LONGUEUR)[c] & (z1 < 0.2 * LONGUEUR)[c]
    piece = np.zeros(len(f), int)
    for i in np.unique(slot):
        for b, r in enumerate((role[i].split("/") * 2)[:2] if roles is not None else [role[i]] * 2):
            g = (slot == i) & (bas == bool(b))
            k = r if roles is not None and ":" in r else (i, r)
            if g.any():
                if k not in cles:
                    cles[k] = len(cles)
                    noms_p.append(r.split(":")[0] if roles is not None else r)
                piece[g] = cles[k]

    for pas in (0.02, 0.3, 0.45, 0.6, 0.8, 1.0, 1.2):  # un modèle trop fin se soude sur une grille plus large, ce qui l'allège
        w, h = souder(v, f, piece, pas)
        ok = (h[:, 0] != h[:, 1]) & (h[:, 1] != h[:, 2]) & (h[:, 0] != h[:, 2]) & (_aires(w, h) > 1e-6)
        seul = np.unique(_cles(*np.sort(h, 1).T), return_index=True)[1]  # faces posées deux fois, une pour chaque côté
        ok &= np.isin(np.arange(len(h)), seul)
        if ok.sum() < 0.9 * FACES[1]:
            break
    ut = w[np.unique(h[ok])]  # la grille large rogne un peu les bouts
    w = (w - [0, (ut[:, 1].min() + ut[:, 1].max()) / 2, ut[:, 2].min()]) * (LONGUEUR / np.ptp(ut[:, 1]))
    # Sens des faces : la normale de l'auteur, puis l'extérieur, morceau par morceau
    na = n[f].sum(1)
    h, uv, slot, piece, na = h[ok], uv[ok], slot[ok], piece[ok], na[ok]
    contre = (np.cross(w[h[:, 1]] - w[h[:, 0]], w[h[:, 2]] - w[h[:, 0]]) * na).sum(1) < 0
    h[contre], uv[contre] = h[contre][:, ::-1], uv[contre][:, ::-1]
    morceau = np.unique(_composantes(h, len(w)), return_inverse=True)[1]
    h2, *_ = orienter(w, h, normales(w, h), morceau, rayons=60_000)
    envers = (h2 != h).any(1)
    h, uv = np.where(envers[:, None], h[:, ::-1], h), np.where(envers[:, None, None], uv[:, ::-1], uv)

    mm, depli = uv_en_mm(w, h, uv, piece)
    # Bords libres de chaque pièce, avant de dédoubler les sommets des arêtes vives
    E, fe = aretes(h)
    libre = E[np.bincount(fe.ravel(), minlength=len(E)) == 1]
    de_sommet = np.zeros(len(w), int)
    de_sommet[h.ravel()] = np.repeat(piece, 3)
    v, h, n, _ = accorder(w, h, normales(w, h), 40.0)
    m = {"v": v, "n": n, "f": h, "uv": np.concatenate([mm, uv], 2), "s": {}, "p": {"piece": piece, "slot": slot}}
    lmax = 1.75 * math.sqrt(_aires(v, h).sum() / (1.3 * FACES[0]) * 4 / math.sqrt(3))
    for _ in range(8):  # sans arrondi : les sommets dédoublés d'une arête vive s'écarteraient
        E, fe = aretes(m["f"])
        long = np.linalg.norm(m["v"][E[:, 0]] - m["v"][E[:, 1]], axis=1) > lmax
        if len(m["f"]) >= FACES[0] and (not long.any() or len(m["f"]) + 2 * long.sum() > 0.8 * FACES[1]):
            break
        if not long.any():
            lmax *= 0.8
            continue
        m = fendre(m, long, None, E, fe)
    v, f, n, piece, slot = m["v"], m["f"], m["n"], m["p"]["piece"], m["p"]["slot"]
    couleur = np.zeros((len(f), 3))
    for i in np.unique(slot):
        couleur[slot == i] = _teinte(mats[i], m["uv"][slot == i][..., 2:])
    d = np.full(len(f), 60.0)
    if len(libre):
        t = np.array([0.1, 0.3, 0.5, 0.7, 0.9])[None, :, None]
        q = ((1 - t) * w[libre[:, 0]][:, None] + t * w[libre[:, 1]][:, None]).reshape(-1, 3)
        q_p = np.repeat(de_sommet[libre[:, 0]], 5)
        for i in np.unique(q_p):
            k = piece == i
            d[k] = np.minimum(60.0, cKDTree(q[q_p == i]).query(v[f[k]].mean(1), distance_upper_bound=60.0)[0])
    i, dos = regard(v, f)
    vu = np.bincount(slot[i], minlength=len(noms)) / max(1, len(i))
    infos = [{"nom": noms[s], "role": role[s], "part": round(float(vu[s]), 4), "couleur": [round(float(x), 3) for x in np.average(couleur[slot == s], axis=0, weights=_aires(v, f[slot == s]))]}
             if (slot == s).any() else {"nom": noms[s], "role": role[s], "part": 0.0, "couleur": None} for s in range(len(noms))]
    ut, j = np.unique(f, return_inverse=True)
    reste, piece = np.unique(piece, return_inverse=True)  # une pièce trop fine pour la grille a pu disparaître
    noms_p = [noms_p[i] for i in reste]
    return {"v": v[ut].astype(np.float32), "f": j.reshape(-1, 3).astype(np.int32), "n": n[ut].astype(np.float32), "piece": piece.astype(np.int32), "uv": m["uv"][..., :2].astype(np.float32),
            "bord": d.astype(np.float32), "couleur": couleur.astype(np.float32), "noms": noms_p}, infos, {"faces": int(len(f)), "pieces": len(noms_p), "dos": round(float(dos.mean()), 4),
                                                                                                         "deplie": round(depli, 3), "paire": paire, "grille": pas}



# --- dossier de modèles

def _ecrire(chemin, m):
    prov = chemin.with_name(f"{chemin.stem}.{os.getpid()}.tmp.npz")  # à part puis renommé : plusieurs processus peuvent préparer le même modèle
    np.savez(prov, **{k: np.array(x) if k == "noms" else x for k, x in m.items()})
    os.replace(prov, chemin)


def _examiner(x):
    u, fiche, dossier, regle = x
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    try:
        m, infos, mesures = preparer(Path(dossier) / fiche["chemin"], regle)
        if not FACES[0] <= mesures["faces"] <= FACES[1]:
            return u, None, f"{mesures['faces']} faces"
        (Path(dossier) / "cache").mkdir(exist_ok=True)
        _ecrire(Path(dossier) / "cache" / f"{u}.npz", m)
        return u, {**{k: fiche[k] for k in ("titre", "auteur", "page", "licence", "chemin")}, "genre": (regle or {}).get("genre", "basket"), "emplacements": infos, **mesures}, ""
    except Exception as e:
        return u, None, f"{type(e).__name__} {e}"[:200]


def copier(a):
    liste, T = json.loads(a.liste.read_text(encoding="utf-8")), table()
    permis = roles_permis()
    for u, r in T["modeles"].items():
        assert {y.split(":")[0] for x in r["roles"].values() for y in x.split("/")} <= permis, (u, "rôle inconnu")
    voulus = sorted(u for u in liste if u not in T["ecarter"] and (a.tout or u in T["modeles"]) and not INTERDIT.search(liste[u]["titre"]))
    if a.seuls:
        voulus = [u for u in voulus if any(u.startswith(s) for s in a.seuls)]
    t0 = time.time()

    def un(u):
        c = a.dossier / liste[u]["chemin"]
        for essai in range(4):
            try:
                if not c.exists():
                    c.parent.mkdir(parents=True, exist_ok=True)
                    prov = c.with_suffix(".tmp")
                    urllib.request.urlretrieve(f"https://huggingface.co/datasets/{DEPOT_1K}/resolve/main/{liste[u]['chemin']}", prov)
                    os.replace(prov, c)
                return u
            except Exception as e:
                erreur = e
                time.sleep(5 * (essai + 1))
        print(u, "non téléchargé", type(erreur).__name__, flush=True)

    with ThreadPoolExecutor(12) as ex:
        bons = [u for u in ex.map(un, voulus) if u]
    print(len(bons), "téléchargés en", round(time.time() - t0), "s", flush=True)
    fiches = {}
    with get_context("spawn").Pool(a.coeurs, maxtasksperchild=20) as pool:
        for u, d, pourquoi in pool.imap_unordered(_examiner, [(u, liste[u], str(a.dossier), None if a.tout else T["modeles"][u]) for u in bons], chunksize=1):
            if d:
                fiches[u] = d
            else:
                print("rejet", u, liste[u]["titre"][:40], ":", pourquoi, flush=True)
    sortie = a.dossier / "modeles.json"
    if a.seuls and sortie.exists():
        fiches = {**json.loads(sortie.read_text(encoding="utf-8")), **fiches}
    prov = sortie.with_suffix(".tmp")
    prov.write_text(json.dumps(dict(sorted(fiches.items())), ensure_ascii=False, indent=0), encoding="utf-8")
    os.replace(prov, sortie)
    if fiches:
        lic = [m["licence"] for m in fiches.values()]
        moyenne = round(np.mean([m["pieces"] for m in fiches.values()]), 1)
        print(len(fiches), "modèles,", moyenne, "pièces en moyenne,", {l: lic.count(l) for l in sorted(set(lic))}, ",", round(time.time() - t0), "s", flush=True)


_FICHES = {}


def modeles(dossier):
    """Fiches des modèles copiés, lues une fois par processus."""
    d = str(Path(dossier).expanduser())
    if d not in _FICHES:
        _FICHES[d] = json.loads((Path(d) / "modeles.json").read_text(encoding="utf-8"))
    return _FICHES[d]


def vraie(graine, dossier, echelle=None, nom=None, reserve=None):
    """Une vraie chaussure tirée au hasard, aux mêmes clés que `chaussures.chaussure`. `echelle` : longueur en mm. `nom` impose un modèle. Une fois sur deux, l'autre pied.
    `reserve` : vrai, trois modèles sur dix, gardés pour le réseau qui lit l'avis d'une tête. Faux, les sept autres, où la tête apprend. Rien, tous."""
    a = np.random.default_rng([117, int(graine)])
    M = modeles(dossier)
    permis = [u for k, u in enumerate(sorted(M)) if reserve is None or (k % 10 in (2, 5, 8)) == reserve]
    i, miroir, longueur = int(a.integers(len(permis))), a.random() < 0.5, a.uniform(90, 300)
    u, d = nom or permis[i], Path(dossier).expanduser()
    echelle, fiche = float(echelle or longueur), M[u]
    c = d / "cache" / f"{u}.npz"
    if not c.exists():
        _examiner((u, fiche, str(d), table()["modeles"].get(u)))
    with np.load(c) as z:
        m = {k: z[k] for k in z.files}
    r = echelle / LONGUEUR
    if miroir:
        s = np.array([-1, 1, 1], np.float32)
        m["v"], m["n"], m["f"], m["uv"] = m["v"] * s, m["n"] * s, m["f"][:, ::-1].copy(), m["uv"][:, ::-1]
    noms = [str(x) for x in m["noms"]]
    return {"v": m["v"] * np.float32(r), "f": m["f"], "n": m["n"], "piece": m["piece"], "noms": noms, "porteur": [-1] * len(noms), "uv": (m["uv"] * np.float32(r)).reshape(-1, 2),
            "bord": m["bord"] * np.float32(r), "couleur": m["couleur"], "source": f"TexVerse (Sketchfab), {fiche['titre']}, {fiche['auteur']}", "page": fiche["page"], "licence": fiche["licence"],
            "mode": "vraie", "genre": fiche["genre"], "id": u}


# --- planche

def _vignette(x):
    import cv2

    from labo.sim2.chaussures import TEINTES, vue

    dossier, u, fiche, L, H = x
    d = vraie(0, dossier, LONGUEUR, nom=u)
    m = {"v": d["v"].astype(float), "f": d["f"]}
    t = TEINTES[d["piece"] % len(TEINTES)]
    im = np.concatenate([vue(m, d["couleur"], 200, 25, L, H), vue(m, t, 200, 25, L, H), vue(m, t, 20, 50, L, H), vue(m, t, 250, -35, L, H)], 1)
    n = len(d["noms"])
    aires = np.bincount(d["piece"], _aires(d["v"], d["f"]), n)
    lignes = np.full((22 + 17 * math.ceil(n / 4), 4 * L, 3), 255, np.uint8)
    titre = fiche["titre"][:44].encode("ascii", "replace").decode()  # OpenCV n'écrit pas les accents
    cv2.putText(lignes, f"{u[:8]} {titre} | {n} pieces | dos {fiche['dos']:.2f} | deplie {fiche['deplie']:.2f} | {d['genre']}", (4, 15), 0, 0.45, (160, 0, 0), 1, cv2.LINE_AA)
    for i, nom in enumerate(d["noms"]):
        x, y = (i % 4) * L + 4, 34 + 17 * (i // 4)
        cv2.rectangle(lignes, (x, y - 10), (x + 12, y + 2), (TEINTES[i % len(TEINTES)] * 255).tolist(), -1)
        cv2.putText(lignes, f"{nom[:26].encode('ascii', 'replace').decode()} {100 * aires[i] / aires.sum():.0f}%", (x + 17, y), 0, 0.42, (0, 0, 0), 1, cv2.LINE_AA)
    return np.concatenate([lignes, im], 0)


def planche(a):
    """Une ou plusieurs images : `sortie.jpg`, ou `sortie_00.jpg`, `sortie_01.jpg` quand il y a plus de `--par` modèles."""
    import cv2

    M = modeles(a.dossier)
    ids = [u for u in sorted(M) if not a.seuls or any(u.startswith(s) for s in a.seuls)]
    with get_context("spawn").Pool(a.coeurs) as pool:
        I = pool.map(_vignette, [(str(a.dossier), u, M[u], a.cote, int(0.72 * a.cote)) for u in ids], chunksize=1)
    for k in range(0, len(I), a.par):
        P, col = I[k:k + a.par], [[], []]
        for im in P:
            col[int(sum(map(len, col[0])) > sum(map(len, col[1])))].append(im)
        h = max(sum(map(len, c)) for c in col)
        blanc = lambda c: np.concatenate(c + [np.full((h - sum(map(len, c)), I[0].shape[1], 3), 255, np.uint8)], 0)
        s = a.sortie if len(I) <= a.par else a.sortie.with_name(f"{a.sortie.stem}_{k // a.par:02d}.jpg")
        cv2.imwrite(str(s), np.concatenate([blanc(c) for c in col if c], 1)[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 88])
        print(s, flush=True)


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="quoi", required=True)
    c = s.add_parser("choisir")
    c.add_argument("liste", type=Path)
    c.add_argument("--meta", type=Path, help="metadata.json déjà téléchargé")
    c = s.add_parser("copier")
    c.add_argument("liste", type=Path)
    c.add_argument("dossier", type=Path)
    c.add_argument("--tout", action="store_true", help="tous les candidats, sans les rôles")
    c.add_argument("--seuls", nargs="*", help="débuts d'identifiants")
    c.add_argument("--coeurs", type=int, default=5)
    c = s.add_parser("planche")
    c.add_argument("dossier", type=Path)
    c.add_argument("sortie", type=Path)
    c.add_argument("--par", type=int, default=12)
    c.add_argument("--cote", type=int, default=300)
    c.add_argument("--seuls", nargs="*", help="débuts d'identifiants")
    c.add_argument("--coeurs", type=int, default=5)
    a = p.parse_args()
    {"choisir": choisir, "copier": copier, "planche": planche}[a.quoi](a)


if __name__ == "__main__":
    principal()
