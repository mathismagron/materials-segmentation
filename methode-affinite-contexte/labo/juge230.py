"""Le juge des chaussures, « juge230 » (E230) : 24 chaussures de synthèse à vérité exacte, chacune photographiée par deux appareils. Douze de développement (c01 à c12), douze scellées (c13 à c24).

    python -m labo.juge230 controler [--machine ~/s]        aucun modèle ni tissu déjà appris, licences libres
    python -m labo.juge230 pieces <modele.glb> --planche p.jpg     les pièces d'un modèle, pour écrire les rôles d'une recette
    python -m labo.juge230 preparer c01 [...]               le .glb devient un maillage : sommets, faces, uv en mm, matière de chaque face (processeur)
    python -m labo.juge230 voisins c01 [...]                ce qui sépare les matières, en chiffres (processeur)
    python -m labo.juge230 apercu c01 [...] --planche p.jpg  couleurs et étiquettes, sans lumière (processeur)
    python -m labo.juge230 essai c01                        quatre lampes, deux poses, peu de rayons : moins d'une minute sur la carte
    python -m labo.juge230 rendre c01 [...] [--appareil a b] [--lampes a|b] [--maillage a|b] [--photos a|b] [--poses a|b]
    python -m labo.juge230 verite c01 [...] [--appareil a b]
    python -m labo.juge230 planche c01 [...] --planche p.jpg

Les recettes sont dans `juge230_dev.json`. Celles des scellées ne sont pas dans le dépôt : `--recettes <fichier>`. Pour elles, rien ne s'affiche d'autre que le nom et la durée.
`rendre` écrit `$MATERIALS_SEG_DATA/juge230a/c01a/` et `juge230b/c01b/` au format `objet.json` (`labo/reel/bonn.py`), et la vérité dans leur dossier `verite`. L'appareil est dans le nom de
l'objet, car la chaîne range son travail par nom d'objet. Une pose finie ne se refait pas : relancer la même commande reprend où elle s'est arrêtée.

Appareil a, façon MARTINE : les 30 LED du dôme fixé à la caméra, un support sombre, un capteur bruité à virgule flottante, le maillage d'un scan.
Appareil b : 30 lampes fixes tout autour de l'objet, d'intensités inégales connues, des photos 8 bits dont quelques blancs sont coupés, un maillage reconstruit à partir de vues.
`--lampes`, `--maillage`, `--photos` et `--poses` changent une seule de ces choses. L'objet s'appelle alors `c01_x<lampes><maillage><photos><poses>`, dans `juge230x`.

Une étiquette par matière de la recette, jamais par couleur, par usure ni par finition. Les pièces trop fines (`incertain`) sortent de la note. La vérité vient toujours du maillage exact.
"""

import argparse
import fnmatch
import hashlib
import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

METHODE = Path(__file__).resolve().parent.parent
RECETTES = Path(__file__).with_name("juge230_dev.json")
CHEZ_NOUS = Path(os.environ.get("JUGE230", Path.home() / "matseg/e230/modeles"))  # modèles téléchargés, et maillages préparés dans `juge230/`
SCELLEES = tuple(f"c{k}" for k in range(13, 25))
INTERDIT = re.compile(r"reebok|\bnano", re.I)  # la marque de `sneakers`
UID = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
LICENCES = ("CC-BY-4.0", "CC0-1.0")
INCERTAIN = 255
REF_A, REF_B = 650.0, 1000.0   # distance où un blanc parfait vaut 1
LONGUEUR = 285.0               # mm
CARTE = "cuda"
ARETE = 2.5                    # mm, plus longue arête du maillage exact


# ------------------------------------------------------------------------------------------------ recettes

def lire_recettes(chemin=None):
    return json.loads(Path(chemin or RECETTES).read_text(encoding="utf-8"))


def scellee(nom):
    return nom[:3] in SCELLEES


def dire(nom, *mots):
    """Une scellée ne montre que son nom et la première information (une durée)."""
    print(nom, *(mots[:1] if scellee(nom) else mots), flush=True)


def etiquettes(rec):
    """Numéro de chaque matière (à partir de 1), et leurs noms. Deux entrées de même `etiquette` sont une seule matière (deux moulages d'un même caoutchouc). `incertain` : 255."""
    noms, de = [], {}
    for m, x in rec["matieres"].items():
        if x.get("incertain"):
            de[m] = INCERTAIN
            continue
        cle = x.get("etiquette", m)
        if cle not in noms:
            noms.append(cle)
        de[m] = noms.index(cle) + 1
    return de, noms


def entrees(rec):
    """Les couples (matière, couleur) posés sur les pièces, dans l'ordre. Chacun est une matière du traceur."""
    vus = []
    for _, r in rec["pieces"]:
        if r and tuple(r.split("/")) not in vus:
            vus.append(tuple(r.split("/")))
    for m, c in vus:
        assert c in rec["matieres"][m]["couleurs"], f"couleur {c} absente de {m}"
    return vus


# ------------------------------------------------------------------------------------------------ modèles et tissus interdits

def modeles_appris(machine=None, scenes=Path.home() / "matseg/e111/sauvegarde/scenes"):
    """Identifiants Sketchfab déjà cités par nos entraînements ou nos juges : listes du dépôt, recettes des lots, `dev2`, `dev3`, banc, et avec `machine` les listes de la machine."""
    s = set()
    fichiers = [f for d in (METHODE / "labo", METHODE / "dev2", METHODE / "dev3", METHODE / "affinite_contexte", METHODE.parent / "banc-synthese", METHODE.parent / "docs") for f in d.rglob("*")
                if f.suffix in (".py", ".json", ".md") and ".venv" not in f.parts and not f.name.startswith("juge230")]
    fichiers += sorted(Path(scenes).glob("*/recettes.jsonl"))
    if machine:
        fichiers += [f for m in ("chaussures*/**/modeles.json", "chaussures_vraies/liste.json", "glb/modeles.json", "pieces/modeles.json") for f in Path(machine).expanduser().glob(m)]
    for f in fichiers:
        s |= set(UID.findall(f.read_text(encoding="utf-8", errors="ignore")))
    return s


def matieres_apprises(scenes=Path.home() / "matseg/e111/sauvegarde/scenes"):
    """Noms des matières mesurées tirées dans au moins une scène de nos lots."""
    s = set()
    for f in sorted(Path(scenes).glob("*/recettes.jsonl")):
        for ligne in f.open(encoding="utf-8"):
            s |= {m["nom"] for m in json.loads(ligne).get("mats", ()) if m.get("sorte") == "mesuree"}
    return s


def fautes(recettes, appris, tissus):
    """Ce qui interdit une recette : modèle ou tissu déjà appris, licence, marque de `sneakers`, modèle pris deux fois, nombre de matières. Liste de phrases, vide si tout va."""
    r, vus = [], {}
    for nom, x in recettes.items():
        m = x["modele"]
        cle = m.get("uid") or m["fichier"]
        if m.get("uid") in appris:
            r.append(f"{nom} : modèle déjà appris ou déjà juge")
        if cle in vus:
            r.append(f"{nom} : même modèle que {vus[cle]}")
        vus[cle] = nom
        if m["licence"] not in LICENCES:
            r.append(f"{nom} : licence {m['licence']}")
        if INTERDIT.search(" ".join([m["titre"], m["auteur"], m.get("etiquettes", ""), m.get("description", "")]).replace("_", " ")):
            r.append(f"{nom} : marque interdite")
        for k, y in x["matieres"].items():
            if y.get("mesuree") in tissus:
                r.append(f"{nom} : {k} est une matière mesurée déjà apprise")
        n = len(etiquettes(x)[1])
        if not 4 <= n <= 9:
            r.append(f"{nom} : {n} matières")
        if not x.get("pieges"):
            r.append(f"{nom} : aucun piège écrit")
        if manque := {r_.split("/")[0] for _, r_ in x["pieces"] if r_} ^ set(x["matieres"]):
            r.append(f"{nom} : matières sans pièce ou sans fiche {sorted(manque)}")
    return r


# ------------------------------------------------------------------------------------------------ du .glb au maillage exact

def lire_glb(chemin):
    """Sommets [S, 3] (z vers le haut), faces, uv par coin, pièce de chaque face, nom des pièces : « matière|noeud »."""
    import trimesh

    scene = trimesh.load(chemin, force="scene", process=False)
    V, F, U, S, noms, decal = [], [], [], [], {}, 0
    for noeud in sorted(scene.graph.nodes_geometry):
        T, nom = scene.graph[noeud]
        g = scene.geometry[nom]
        if not hasattr(g, "faces") or not len(g.faces):
            continue
        f = np.asarray(g.faces)
        uv = getattr(g.visual, "uv", None)
        uv = np.full((len(g.vertices), 2), np.nan) if uv is None or len(uv) != len(g.vertices) else np.asarray(uv, float)
        cle = f"{getattr(getattr(g.visual, 'material', None), 'name', None) or ''}|{noeud}"
        noms.setdefault(cle, len(noms))
        V.append(trimesh.transform_points(np.asarray(g.vertices, float), T)), F.append(f + decal), U.append(uv[f]), S.append(np.full(len(f), noms[cle]))
        decal += len(g.vertices)
    v = np.vstack(V) @ np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])  # glTF a l'axe Y vers le haut
    return v, np.vstack(F), np.concatenate(U), np.concatenate(S), list(noms)


def aires(v, f):
    return np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2


def morceaux(v, f, piece, noms, quoi=()):
    """Coupe en morceaux connexes les pièces citées dans `quoi` (motifs) : « nom#0 » est le plus grand."""
    from labo.sim2.texverse import _composantes, souder

    noms, piece = list(noms), piece.copy()
    for k in [k for k, n in enumerate(noms) if any(fnmatch.fnmatchcase(n, q) for q in quoi)]:
        i = np.flatnonzero(piece == k)
        w, g = souder(v, f[i], np.zeros(len(i), int), np.ptp(v, axis=0).max() * 1e-5)
        c = np.unique(_composantes(g, len(w)), return_inverse=True)[1]
        a = np.bincount(c, aires(v, f[i]))
        rang = np.argsort(np.argsort(-a, kind="stable"))
        for j in range(len(a)):
            noms.append(f"{noms[k]}#{j}")
        piece[i] = len(noms) - len(a) + rang[c]
    return piece, noms


def normales(v, f, angle):
    """Une normale par coin [F, 3, 3] : moyenne, pesée par les angles, des faces voisines d'orientation proche. Une arête vive garde ses deux côtés."""
    import scipy.sparse as sp

    g = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    g /= np.linalg.norm(g, axis=1, keepdims=True).clip(1e-20)
    p = v[f]
    a, b = np.roll(p, -1, 1) - p, np.roll(p, 1, 1) - p
    w = np.arccos(np.clip((a * b).sum(2) / (np.linalg.norm(a, axis=2) * np.linalg.norm(b, axis=2)).clip(1e-20), -1, 1))
    coin = f.ravel()
    M = sp.csr_matrix((np.ones(len(coin), np.int8), (coin, np.arange(len(coin)))), (len(v), len(coin)))
    n, limite = np.zeros((len(coin), 3)), math.cos(math.radians(angle))
    paires = (M.T @ M).tocoo()
    i, j = paires.row, paires.col
    ok = (g[i // 3] * g[j // 3]).sum(1) > limite
    for k in range(3):
        n[:, k] = np.bincount(i[ok], (w.ravel()[j] * g[j // 3, k])[ok], len(coin))
    n /= np.linalg.norm(n, axis=1, keepdims=True).clip(1e-20)
    return n.reshape(-1, 3, 3)


def subdiviser(v, f, n, uv, attributs, lmax):
    """Coupe en deux les arêtes plus longues que `lmax` mm, en suivant la surface courbe que donnent les normales (triangles PN). Les bords de pièce et les arêtes vives restent droits : rien ne s'ouvre."""
    from labo.sim2.chaussures import aretes, fendre

    m = {"v": v, "n": n, "f": f, "uv": uv, "s": {}, "p": attributs}
    for _ in range(12):
        E, fe = aretes(m["f"])
        long = np.linalg.norm(m["v"][E[:, 0]] - m["v"][E[:, 1]], axis=1) > lmax
        if not long.any():
            break
        assert len(m["f"]) < 900_000, "maillage trop lourd"
        lisse = np.bincount(fe.ravel(), minlength=len(E)) == 2
        a, b = E[long].T
        P, Q, Na, Nb = m["v"][a], m["v"][b], m["n"][a], m["n"][b]
        bosse = -(((Q - P) * Na).sum(1, keepdims=True) * Na + ((P - Q) * Nb).sum(1, keepdims=True) * Nb) / 8
        s = len(m["v"])
        m = fendre(m, long, None, E, fe)
        m["v"][s:] += np.where(lisse[long][:, None], bosse, 0)
    return m["v"], m["f"], m["n"], m["uv"], m["p"]


def role_de(nom, regles):
    """Le rôle d'une pièce : la première règle dont le motif convient. Rien : la pièce est retirée."""
    for motif, r in regles:
        if fnmatch.fnmatchcase(nom, motif):
            return r
    raise ValueError(f"pièce sans rôle : {nom}")


def chemin_glb(rec):
    return CHEZ_NOUS / rec["modele"]["fichier"]


def preparer(rec, glb=None):
    """Le maillage exact d'une recette : debout, pointe vers +y, `longueur` mm, une seule chaussure, uv en mm. Rend les tableaux du .npz.

    `m` : couple (matière, couleur) de chaque face, dans l'ordre de `entrees`. `e` : étiquette (1 et plus, 255 incertain)."""
    from labo.sim2.texverse import _cles, _composantes, _tour, au_sol, debout, separer, souder, uv_en_mm

    v, f, uv, piece, noms = lire_glb(glb or chemin_glb(rec))
    piece, noms = morceaux(v, f, piece, noms, rec["modele"].get("morceaux", ()))
    E = entrees(rec)
    presentes = set(np.unique(piece).tolist())
    roles = [role_de(noms[k], rec["pieces"]) if k in presentes else None for k in range(len(noms))]
    garde = np.array([bool(r) for r in roles])[piece] & (aires(v, f) > 1e-14 * np.ptp(v, axis=0).max() ** 2)
    f, uv, piece = f[garde], uv[garde], piece[garde]
    for axe, degres in rec["modele"].get("redresser", ()):
        v = v @ _tour(axe, degres).T
    if rec["modele"].get("paire"):
        g = separer(v, f, rec["modele"]["paire"])
        assert not g.all(), "paire annoncée, une seule chaussure trouvée"
        f, uv, piece = f[g], uv[g], piece[g]
    R = _tour("z", rec["modele"].get("tourner", 0)) @ debout(v[np.unique(f)])
    if rec["modele"].get("poser"):
        R = au_sol(v[np.unique(f)] @ R.T) @ R
    v = v @ R.T
    u = v[np.unique(f)]
    echelle = rec["modele"].get("longueur", LONGUEUR) / np.ptp(u[:, 1])
    v = (v - [(u[:, 0].min() + u[:, 0].max()) / 2, (u[:, 1].min() + u[:, 1].max()) / 2, u[:, 2].min()]) * echelle
    for motif, dz in rec["modele"].get("monter", ()):  # une première de propreté noyée sous le dessus de la semelle : relevée là où le pied entre, pas à la pointe
        i = np.unique(f[np.isin(piece, [k for k, n in enumerate(noms) if fnmatch.fnmatchcase(n, motif)])])
        t = np.clip((0.68 - v[i, 1] / np.ptp(v[np.unique(f), 1]) - 0.5) / 0.15, 0, 1)
        v[i, 2] += dz * t * t * (3 - 2 * t)
    w, h = souder(v, f, piece, 0.02)
    ok = (h[:, 0] != h[:, 1]) & (h[:, 1] != h[:, 2]) & (h[:, 0] != h[:, 2]) & (aires(w, h) > 1e-6)
    seul = np.zeros(len(h), bool)
    seul[np.unique(_cles(*np.sort(h, 1).T), return_index=True)[1]] = True  # une face posée deux fois, une pour chaque côté
    h, uv, piece = h[ok & seul], uv[ok & seul], piece[ok & seul]
    mm, deplie = uv_en_mm(w, h, uv, piece)
    # une normale par coin, puis les coins de même sommet et de même normale se rejoignent
    nc = normales(w, h, rec["modele"].get("angle", 40.0))
    j = _cles(h.ravel(), *np.round(nc.reshape(-1, 3) * 500).astype(np.int64).T)
    premier = np.unique(j, return_index=True)[1]
    v2, n2, f2 = w[h.ravel()[premier]], nc.reshape(-1, 3)[premier], j.reshape(-1, 3)
    v2, f2, n2, mm, p = subdiviser(v2, f2, n2, mm, {"piece": piece}, rec["modele"].get("arete", ARETE))
    piece = p["piece"]
    de = etiquettes(rec)[0]
    entree = np.array([E.index(tuple(r.split("/"))) if r else -1 for r in roles])
    etiq = np.array([de[m] for m, _ in E])
    m = entree[piece]
    return {"v": v2.astype(np.float32), "f": f2.astype(np.int32), "n": n2.astype(np.float32), "uv": mm.astype(np.float32), "m": m.astype(np.uint8), "e": etiq[m].astype(np.uint8),
            "piece": np.unique(piece, return_inverse=True)[1].astype(np.int16), "deplie": np.float32(deplie)}


def dossier_maillages(recettes):
    """Les maillages préparés vont à côté des recettes scellées, ou avec les modèles."""
    p = Path(recettes or RECETTES)
    return p.parent / "modeles" if p.resolve() != RECETTES.resolve() else CHEZ_NOUS / "juge230"


# ------------------------------------------------------------------------------------------------ matières

def bruit(graine, echelle, x):
    """Champ lent d'écart type 1, de taille `echelle` mm, aux points [N, 3]."""
    h = np.random.default_rng(graine)
    k = h.normal(size=(14, 3)) * 2 * math.pi / echelle / 1.7
    return np.cos(x @ k.T + h.uniform(0, 2 * math.pi, 14)).sum(1) / math.sqrt(7)


def masque(nom, v, n, graine):
    """Où porte un état, de 0 à 1. La pointe est vers +y, le sol en z = 0."""
    y, z = (v[:, 1] - v[:, 1].min()) / np.ptp(v[:, 1]), v[:, 2] / np.ptp(v[:, 2])
    marche = lambda x, a, b: np.clip((x - a) / (b - a), 0, 1)
    tache = marche(bruit(graine, 28.0, v), -0.3, 0.7)
    return {"partout": np.ones(len(v)), "taches": tache, "bas": marche(-v[:, 2], -32.0, -4.0) * (0.45 + 0.55 * tache), "bout": marche(y, 0.80, 0.95) * (0.4 + 0.6 * tache),
            "talon": marche(-y, -0.18, -0.05) * (0.4 + 0.6 * tache), "pli": np.exp(-((y - 0.70) / 0.075) ** 2) * marche(n[:, 2], 0.0, 0.5) * marche(z, 0.1, 0.25)}[nom]


def tuile(ref):
    """Une tuile faite par le code, sans la banque : (nom, graine). Les graines de nos lots vont de 0 à 15."""
    from labo.sim2.matieres import _tuile

    assert ref[1] >= 100, "tuile déjà vue à l'apprentissage : prendre une graine de 100 ou plus"
    from labo.sim2.reliefs import NOMS

    return _tuile("relief" if ref[0] in NOMS else "etat", ref[0], ref[1])


def scene(rec, z, support=None):
    """(description, tableaux) au format 2 du traceur, à partir du maillage exact `z`."""
    from labo.sim2.banque import creuser

    E, de = entrees(rec), etiquettes(rec)[0]
    f, m = np.asarray(z["f"]), np.asarray(z["m"]).astype(int)
    F, coin = len(f), f.ravel()
    X, N, e3 = np.asarray(z["v"], float)[coin], np.asarray(z["n"], float)[coin], np.repeat(m, 3)
    piece = np.repeat(np.asarray(z["piece"]).astype(int), 3)
    geo = {"rho": np.zeros((3 * F, 3)), "f0": np.zeros((3 * F, 3)), "r1": np.ones(3 * F), "r2": np.ones(3 * F), "m": np.zeros(3 * F)}
    uv, mats = np.asarray(z["uv"], float).reshape(-1, 2).copy(), []
    for k, (nom, couleur) in enumerate(E):
        x, ici, graine = rec["matieres"][nom], e3 == k, 230 + 17 * k
        c = np.asarray(x["couleurs"][couleur], float)
        P = X[ici]
        d = {"nom": nom, "sorte": nom, "metal": float(x.get("metal", 0)), "w2": x.get("w2", 0.0), "sigma": x.get("sigma", 0.0), "sheen": x.get("sheen", 0.0), "sheen_r": x.get("sheen_r", 0.4), "vernis": x.get("vernis", 0.0),
             "vernis_r": x.get("vernis_r", 0.06), "aniso": x.get("aniso", 0.0), "fond": 1.0, "creux": 0.0, "substance": x.get("sur", "tissu")}
        if x.get("sss_mm"):
            d["sss_mm"] = x["sss_mm"]
        r = np.full(len(P), x.get("r", 1.0))
        if x.get("patine"):  # usage : brillance et couleur qui varient lentement, sans limite nette
            r, c = r * np.exp(x["patine"] * bruit(graine, 45.0, P)), c * np.exp(0.5 * x["patine"] * bruit(graine + 1, 60.0, P))[:, None]
        angle, zoom = math.radians(x.get("angle", 0.0)), x.get("zoom", 1.0)
        if "mesuree" in x:  # mat parfait pour le traceur, corrigé ensuite pixel par pixel
            moyenne = np.array(x["albedo"])
            d |= {"mesuree": x["mesuree"], "gain": (np.asarray(x["couleurs"][couleur]) / moyenne.clip(1e-3)).tolist(), "rho0": np.clip(x["couleurs"][couleur], 0.03, 0.85).tolist()}
            geo["rho"][ici], geo["f0"][ici] = np.clip(c, 0.03, 0.85), 0
        elif d["metal"]:
            d["fond"] = 0.0
            geo["f0"][ici], geo["r1"][ici], geo["r2"][ici] = np.clip(c, 0.02, 0.98), r, r * x.get("ratio2", 1.0)
        else:
            geo["rho"][ici], geo["f0"][ici], geo["r1"][ici], geo["r2"][ici] = c, x.get("f0", 0.04), r, r * x.get("ratio2", 1.0)
        a, s = math.cos(angle), math.sin(angle)
        U = uv[ici]
        uv[ici] = (np.stack([a * U[:, 0] - s * U[:, 1], s * U[:, 0] + a * U[:, 1]], 1) / zoom) + 13.7 * k + 5.3 * piece[ici][:, None]
        couches = []
        if x.get("tuile") and "mesuree" not in x:
            couches.append(("A", x["tuile"]))
        if x.get("etat"):
            couches.append(("B", x["etat"][:3]))
            geo["m"][ici] = x["etat"][3] * masque(x["etat"][4], np.asarray(z["v"], float), np.asarray(z["n"], float), graine)[coin][ici]
        for lettre, (motif, g, cote) in couches:
            t = tuile((motif, g))
            d["cote" + lettre] = float(cote or t.cote)
            for q in "hrcsw":
                y = getattr(t, q)
                if y is not None and np.abs(y).max() > 1e-6:
                    geo[f"t{lettre}{k}_{q}"] = (y * (d["cote" + lettre] / t.cote) if q == "h" else y).astype(np.float32)
            if lettre == "A" and t.creux and t.h is not None:
                geo[f"tA{k}_c"] = (geo.get(f"tA{k}_c", 0) + creuser(t) * np.ones(3, np.float32)).astype(np.float32)
        mats.append(d)
    geo["r1"], geo["r2"], geo["rho"] = np.clip(geo["r1"], 0.03, 1), np.clip(geo["r2"], 0.03, 1), np.clip(geo["rho"], 0.003, 0.95)
    # Tangente en travers des stries, comme `usine.attributs`
    U, p = uv.reshape(F, 3, 2), np.asarray(z["v"], float)[f]
    e1, e2, d1, d2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0], U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]
    t = (e2 * d1[:, :1] - e1 * d2[:, :1]) * np.sign(d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1])[:, None]
    t = np.where(np.linalg.norm(t, axis=1, keepdims=True) > 1e-9, t, e1)
    geo["tan"] = np.repeat(t / np.linalg.norm(t, axis=1, keepdims=True).clip(1e-12), 3, 0)
    geo |= {"v": np.asarray(z["v"], np.float32), "f": f.astype(np.int32), "n": np.asarray(z["n"], np.float32), "e": m, "e_vrai": np.asarray(z["e"]).astype(int), "uv": uv}
    return {"format": 2, "mats": mats, "support": support, "cible": [0.0, 0.0, 0.0]}, geo


class Teintee:
    """Une BTF dont on change la couleur sans toucher au reflet. La base ne garde qu'un produit : teindre un cuir clair en noir par un simple facteur éteindrait aussi son reflet.

    Le reflet est ce qui dépasse, dans les trois couleurs à la fois, la valeur médiane basse du point sur toutes les lumières. Il est blanc et reste tel quel. Le reste prend la couleur voulue."""

    def __init__(self, mat):
        self.mat = mat
        self.largeur, self.hauteur, self.cote_mm = mat.largeur, mat.hauteur, mat.cote_mm

    def rapport(self, texels, vues, lumieres, gain=1.0, rho0=1.0):
        import torch

        from labo.sim2.mesurees import valeurs

        m = self.mat
        t = lambda x: torch.as_tensor(x, dtype=torch.float32, device=lumieres.device)
        f = valeurs(m, texels, vues) / m.dome.cos[:, None]
        face = f[:, m.dome.cos > 0.5]
        mat = face.kthvalue(max(1, round(0.3 * face.shape[1])), dim=1, keepdim=True).values  # partie mate de ce point, vue d'ici. `quantile` refuse un aussi grand tableau
        reflet = (f - mat).clamp_min(0).amin(-1, keepdim=True)
        f = (f - reflet) * t(gain) + reflet
        il, pl = m.dome(lumieres)
        x = f[torch.arange(len(texels), device=f.device)[:, None, None], il]
        return (x * pl[..., None]).sum(2) * math.pi / t(rho0)


_CHARGEES = {}


def charger_mesuree(nom, dev):
    """Remplace `mesurees.charger` : mêmes fichiers, les BTF passent par `Teintee`."""
    from labo.sim2 import mesurees as B
    from labo.sim2 import tissus_axf

    if (nom, str(dev)) not in _CHARGEES:
        _CHARGEES[nom, str(dev)] = tissus_axf.lire(B.dossier() / f"{nom}.npz", dev) if nom.startswith("axf") else Teintee(B.lire(B.dossier() / f"{nom}.btf", dev))
    return _CHARGEES[nom, str(dev)]


ANGLES = (0, 4, 8, 13, 19, 26, 34)  # écart au miroir, en degrés
TAILLES = (0.25, 0.6, 1.2, 2.4)     # mm : ce qu'il reste du relief vu de plus en plus gros, donc la taille du motif et pas seulement sa force


def signature(x):
    """Ce que l'image montre d'une matière sans sa couleur : reflet selon l'écart au miroir (logarithme, comme `matieres.profil`), relief encore visible à chaque taille de `TAILLES`, duvet."""
    import torch

    if "mesuree" not in x:
        from labo.sim2.tuile import fiche

        q, relief = {}, np.zeros(len(TAILLES))
        if x.get("tuile"):
            t = tuile(x["tuile"][:2])
            zoom = (x["tuile"][2] or t.cote) / t.cote
            q = fiche(t, TAILLES[0] / zoom)  # agrandir la tuile et sa hauteur garde les pentes
            relief = np.array([fiche(t, a / zoom).get("pente_vue", 0.0) for a in TAILLES])
        fin = max(0.0, q.get("pente", 0.0) ** 2 - q.get("pente_vue", 0.0) ** 2)
        s = []
        for a in ANGLES:
            c2 = math.cos(math.radians(a)) ** 2
            D = lambda r: (lambda k: k * k / (math.pi * (c2 * (k * k - 1) + 1) ** 2))(min(1.0, math.sqrt(max(r, 0.03) ** 4 + 2 * fin)))
            w = x.get("w2", 0.0)
            f0 = float(np.mean(list(x["couleurs"].values())[0])) if x.get("metal") else x.get("f0", 0.04)
            s.append(math.log1p((f0 * min((1 - w) * D(x["r"]) + w * D(min(1, x["r"] * x.get("ratio2", 1.0))), 400) + x.get("vernis", 0) * 0.04 * min(D(x.get("vernis_r", 0.06)), 400)) / 0.04))
        return np.array(s), relief, x.get("sheen", 0.0)
    mat = charger_mesuree(x["mesuree"], "cpu")
    n = 60
    g = (torch.arange(n) + 0.5) * TAILLES[0]
    from labo.sim2.mesurees import texels

    B_, A_ = torch.meshgrid(g, g, indexing="ij")
    tx, mi = texels(mat, torch.stack([A_.reshape(-1), B_.reshape(-1)], 1) / x.get("zoom", 1.0))
    ret = torch.cat([mi, torch.ones_like(mi[:, :1])], 1)
    d = lambda t, p: torch.tensor([math.sin(t) * math.cos(p), math.sin(t) * math.sin(p), math.cos(t)], dtype=torch.float32)
    L = torch.stack([d(math.radians(2 * a), p) for a in ANGLES for p in np.arange(8) * math.pi / 4] + [d(math.radians(62), p) for p in np.arange(8) * math.pi / 4])
    c = np.asarray(list(x["couleurs"].values())[0])
    f = torch.cat([mat.rapport(tx[i], d(0.02, 0.0) * ret[i], L[None] * ret[i][:, None], c / np.maximum(x["albedo"], 1e-3), 1.0) for i in torch.arange(n * n).split(900)])  # pi fois la BRDF
    g_, m = f[:, :8 * len(ANGLES)].reshape(-1, len(ANGLES), 8, 3).mean((0, 2)), f[:, -8:].mean(-1)
    # reflet blanc : ce qui dépasse la valeur loin du miroir, dans la couleur la plus sombre. F0 D = 4 fois la BRDF du reflet, à incidence presque normale
    s = np.log1p((4 / math.pi * (g_ - g_[-1:]).amin(-1).clamp_min(0) / 0.04).numpy())
    m, relief = (m / m.mean(0).clamp_min(1e-4)).T.view(1, 8, n, n), []
    for a in TAILLES:  # contraste sous une lampe rasante, qui vaut environ 1,9 fois la pente
        k = max(1, round(a / TAILLES[0]))
        relief.append(float(torch.nn.functional.avg_pool2d(m, k, 1).flatten(2).std(-1).mean() / 1.9))
    return s, np.array(relief), 0.0


def ecarts(rec):
    """Pour chaque couple de matières notées : écart de reflet, de relief et de duvet, et le verdict « sûr », « limite » ou « impossible »."""
    de = etiquettes(rec)[0]
    S = {m: signature(x) for m, x in rec["matieres"].items() if de[m] != INCERTAIN}
    noms, sortie = list(S), {}
    for i, a in enumerate(noms):
        for b in noms[:i]:
            if de[a] == de[b]:
                continue
            (sa, ra, da), (sb, rb, db) = S[a], S[b]
            reflet, relief, duvet = float(np.abs(sa - sb).max()), float(np.abs(np.log((ra + 0.03) / (rb + 0.03))).max()), abs(da - db)
            force = max(reflet / 0.6, relief / 0.6, duvet / 0.3)
            if rec["matieres"][a].get("metal", 0) != rec["matieres"][b].get("metal", 0):
                force = max(force, 2.0)
            sortie[b, a] = (round(reflet, 2), round(relief, 2), round(duvet, 2), "sûr" if force >= 1.3 else "limite" if force >= 0.7 else "impossible")
    return sortie


# ------------------------------------------------------------------------------------------------ appareils

def regard(C, cible):
    """Rotation caméra vers monde, z vers la cible, x horizontal (OpenCV : y vers le bas)."""
    z = (cible - C) / np.linalg.norm(cible - C)
    x = np.cross(z, [0, 0, 1.0])
    x /= np.linalg.norm(x)
    return np.stack([x, np.cross(z, x), z], 1)


def poses(v, p, graine):
    """Caméras (K, R, C, taille) réparties en azimut et en élévation. Une même taille de pixel sur l'objet, et un cadre serré sur lui."""
    h = np.random.default_rng([230, graine])
    v = v[np.random.default_rng(0).permutation(len(v))[:40_000]]
    centre, (bas, haut), n = (v.min(0) + v.max(0)) / 2, np.sin(np.radians(p["elevation"])), p["n"]
    tour, sortie = h.uniform(0, 2 * math.pi), []
    for k in range(n):
        el = math.asin(bas + (haut - bas) * ((k * 0.754877666 + 0.31) % 1.0))
        az = tour + 2 * math.pi * k / n
        C = centre + p["distance"] * np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
        R = regard(C, centre)
        c = (v - C) @ R
        f = p["distance"] / p["mm_px"]
        q = f * c[:, :2] / c[:, 2:]
        a, b = np.floor(q.min(0)) - 12, np.ceil(q.max(0)) + 12
        K = np.array([[f, 0, -a[0]], [0, f, -a[1]], [0, 0, 1.0]])
        sortie.append((K, R, C, tuple(int(t) for t in (b - a + 1)[::-1])))
    return sortie, centre


def lampes(p, P, centre, dome):
    """[V, L, 3] dans le monde. `dome` : les LED du fichier de MARTINE, liées à la caméra. Sinon une sphère presque entière, fixe dans la pièce."""
    if p["genre"] == "martine":
        pos = np.array([x["position"] for x in sorted(json.loads(Path(dome).read_text(encoding="utf-8"))["leds"], key=lambda x: int(x["index"]))])
        return np.stack([C + (pos + [0, 0, np.linalg.norm(C - centre) - 600.0]) @ R.T for _, R, C, _ in P])  # le dôme entoure l'objet, posé à 600 mm de la caméra
    h, n = np.random.default_rng([231, p["graine"]]), p["n"]
    z = p["bas"] + (0.995 - p["bas"]) * (np.arange(n) + 0.5) / n
    a = h.uniform(0, 6.28) + np.arange(n) * math.pi * (3 - 5**0.5)
    d = np.stack([np.sqrt(1 - z**2) * np.cos(a), np.sqrt(1 - z**2) * np.sin(a), z], 1) + 0.04 * h.normal(size=(n, 3))
    x = centre + p["rayon"] * d / np.linalg.norm(d, axis=1, keepdims=True)
    return np.repeat(x[None], len(P), 0)


def angles_camera(L, P, centre):
    """Angle lampe, objet, caméra [V, L] en degrés."""
    u = lambda x: x / np.linalg.norm(x, axis=-1, keepdims=True)
    C = np.stack([p[2] for p in P])
    return np.degrees(np.arccos(np.clip((u(L - centre) * u(C - centre)[:, None]).sum(-1), -1, 1)))


def intensites(p, n):
    """Force relative de chacune des `n` lampes, connue."""
    return np.exp(np.clip(np.random.default_rng([232, p["graine"]]).normal(size=n), -2, 2) * p.get("inegales", 0.0))


def photographier(v, p, graine, exposition=1.0, force=None):
    """De l'image exacte [L, h, w, 3] (1 : blanc parfait face à la lampe) à ce qu'écrit l'appareil, dans la même unité, et la valeur d'un pixel coupé [L, 3].

    « martine » : capteur linéaire à virgule flottante, bruit de variance a + b I, coupé à 1. « huit_bits » : exposition propre à l'objet, quantification sur 255, JPEG."""
    from affinite_contexte.calibration import echelle_rvb

    h = np.random.default_rng([233, graine])
    if p["genre"] == "martine":
        k = (31_500.0 / REF_A**2 / np.pi * np.asarray(echelle_rvb())).astype(np.float32)  # le facteur que `charger_libre` remettra
        I = v * k
        I = I + np.sqrt(p["bruit"][0] + p["bruit"][1] * np.maximum(I, 0)) * h.standard_normal(v.shape, np.float32)
        return np.minimum(I, 1.0) / k, np.repeat((1 / k)[None], len(v), 0)
    k = (exposition * force).astype(np.float32)[:, None, None, None]
    I = v * k
    I = np.clip(np.round(255 * (I + np.sqrt(p["bruit"][0] + p["bruit"][1] * np.maximum(I, 0)) * h.standard_normal(v.shape, np.float32))), 0, 255).astype(np.uint8)
    if p.get("jpeg"):
        import io

        from PIL import Image

        def passer(im):
            b = io.BytesIO()
            Image.fromarray(im).save(b, "JPEG", quality=p["jpeg"], subsampling=0)
            return np.asarray(Image.open(b))

        with ThreadPoolExecutor(4) as ex:
            I = np.stack(list(ex.map(passer, I)))
    return I.astype(np.float32) / 255 / k, np.repeat(1 / k[:, 0, 0], 3, 1)


# ------------------------------------------------------------------------------------------------ maillage donné

def lisser(v, f, sigma):
    """Diffusion de portée `sigma` mm sur un maillage soudé, avec un pas gonflant qui évite de rétrécir l'objet (Taubin)."""
    import scipy.sparse as sp

    e = np.unique(np.sort(np.concatenate([f[:, :2], f[:, 1:], f[:, ::2]]), 1), axis=0)
    W = sp.coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), (len(v), len(v))).tocsr()
    W = sp.diags(1 / np.asarray(W.sum(1)).ravel().clip(1)) @ W
    l2 = float(((v[e[:, 0]] - v[e[:, 1]]) ** 2).sum(1).mean())
    for _ in range(max(1, round(2 * sigma**2 / (0.5 * l2)))):
        v = v + 0.5 * (W @ v - v)
        v = v - 0.12 * (W @ v - v)
    return v


def scanner(z, p):
    """Le maillage d'un bon scan : le vrai, à une petite erreur lente près."""
    v, n = np.asarray(z["v"], float), np.asarray(z["n"], float)
    v = v + n * (p["erreur_mm"] * bruit(p["graine"], p["echelle_mm"], v))[:, None]
    from labo.sim2.texverse import souder

    f = np.asarray(z["f"])
    w, g = souder(v, f, np.asarray(z["piece"]).astype(int), 0.02)
    return w.astype(np.float32), g[(g[:, 0] != g[:, 1]) & (g[:, 1] != g[:, 2]) & (g[:, 0] != g[:, 2])].astype(np.int32)


def normales_faces(v, f):
    g = np.cross(v[f[:, 1]].astype(float) - v[f[:, 0]], v[f[:, 2]].astype(float) - v[f[:, 0]])
    return g / np.linalg.norm(g, axis=1, keepdims=True).clip(1e-20)


def tirer_points(v, f, n, graine=0):
    """`n` points répartis selon l'aire, et leur face."""
    h = np.random.default_rng(graine)
    a = np.cumsum(aires(np.asarray(v, float), f))
    i = np.searchsorted(a, (np.arange(n) + h.random(n)) / n * a[-1]).clip(0, len(f) - 1)
    r, s = np.sqrt(h.random(n)), h.random(n)
    t = np.asarray(v, float)[f[i]]
    return (1 - r)[:, None] * t[:, 0] + (r * (1 - s))[:, None] * t[:, 1] + (r * s)[:, None] * t[:, 2], i


def ecart_normales(v, f, z, n=60_000):
    """Angle médian, en degrés, entre les faces du maillage donné et la vraie surface la plus proche. Le sens ne compte pas."""
    from scipy.spatial import cKDTree

    vrai, i = tirer_points(z["v"], z["f"], 600_000)
    p, j = tirer_points(v, f, n, 1)
    d, k = cKDTree(vrai).query(p, distance_upper_bound=2.0)
    ok = np.isfinite(d)
    c = np.abs((normales_faces(v, f)[j[ok]] * normales_faces(z["v"], z["f"])[i[k[ok]]]).sum(1))
    return float(np.degrees(np.arccos(np.clip(c, 0, 1))).mean()), float(np.median(d[ok]))


def reconstruire(z, premier, p):
    """Le maillage qu'une reconstruction multi-vues donnerait : cartes de profondeur de `vues` directions fondues dans une grille de `maille_mm`, iso-surface, lissage, erreur lente, puis un grain réglé
    pour que les normales se trompent de `normales_deg` degrés en moyenne. L'intérieur jamais vu est bouché. `premier(origines, directions)` rend (face ou -1, distance), en numpy."""
    from skimage.measure import marching_cubes

    v, f = np.asarray(z["v"], float), np.asarray(z["f"])
    pas, coupe = p["maille_mm"], 1.7 * p["maille_mm"]
    lo, hi = v.min(0) - 4 * pas, v.max(0) + 4 * pas
    taille = np.ceil((hi - lo) / pas).astype(int)
    centre, R = (lo + hi) / 2, np.linalg.norm(hi - lo) / 2
    X, Y, Z = (lo[k] + pas * np.arange(taille[k], dtype=np.float32) for k in range(3))
    somme, poids = np.zeros(taille, np.float32), np.zeros(taille, np.float32)
    n_f, V = normales_faces(v, f), p["vues"]
    for k in range(V):
        c = 1 - 2 * (k + 0.5) / V
        d = np.array([math.sqrt(1 - c * c) * math.cos(k * 2.399963), math.sqrt(1 - c * c) * math.sin(k * 2.399963), c])
        x = np.cross(d, [0.3, 0.2, 0.93])
        x /= np.linalg.norm(x)
        y = np.cross(d, x)
        g = pas * 0.6
        m = int(2 * R / g) + 2
        a = -R + g * np.arange(m)
        A, B = np.meshgrid(a, a, indexing="ij")
        o = centre + R * d + A.ravel()[:, None] * x + B.ravel()[:, None] * y
        face, t = premier(o, np.broadcast_to(-d, o.shape))
        prof = np.where(face >= 0, t, np.inf).reshape(m, m).astype(np.float32)
        cos = np.where(face >= 0, np.abs(n_f[np.maximum(face, 0)] @ d), 0.3).reshape(m, m).astype(np.float32)
        # chaque case se projette sans perspective : somme de trois tableaux à une dimension
        q = lambda w: ((X - centre[0]) * w[0])[:, None, None] + ((Y - centre[1]) * w[1])[None, :, None] + ((Z - centre[2]) * w[2])[None, None]
        i, j = np.clip(((q(x) + R) / g + 0.5).astype(np.int32), 0, m - 1), np.clip(((q(y) + R) / g + 0.5).astype(np.int32), 0, m - 1)
        s = prof[i, j] - (R - q(d)).astype(np.float32)
        ok = s > -coupe
        w = np.where(ok, cos[i, j].clip(0.1), 0)
        somme += w * np.minimum(np.where(ok, s, 0), coupe)
        poids += w
    champ = np.where(poids > 0, somme / np.maximum(poids, 1e-6), -coupe)
    w, g, *_ = marching_cubes(np.pad(champ, 1, constant_values=coupe), 0.0)
    w = lo + (w - 1) * pas
    import scipy.sparse as sp
    from scipy.sparse.csgraph import connected_components

    e = np.concatenate([g[:, :2], g[:, 1:]])
    c = connected_components(sp.coo_matrix((np.ones(len(e)), e.T), (len(w), len(w))), directed=False)[1][g[:, 0]]
    g = g[np.bincount(c, aires(w, g))[c] > 60.0]  # les poussières
    ut, g = np.unique(g, return_inverse=True)
    w, g = w[ut], g.reshape(-1, 3).astype(np.int32)
    w = lisser(w, g, p["lissage_mm"])
    n = np.zeros_like(w)
    for k in range(3):
        for a in range(3):
            n[:, a] += np.bincount(g[:, k], normales_faces(w, g)[:, a], len(w))
    n /= np.linalg.norm(n, axis=1, keepdims=True).clip(1e-9)
    w = w + n * (p["erreur_mm"] * bruit(p["graine"], p["echelle_mm"], w))[:, None]
    grain, bas, haut = np.random.default_rng(p["graine"]).normal(size=len(w)), 0.0, 0.3 * pas
    vise, mieux = p["normales_deg"], w
    if ecart_normales(w, g, z)[0] < vise:  # sinon le lissage a déjà fait mieux que la cible
        for _ in range(7):
            milieu = (bas + haut) / 2
            mieux = w + n * (milieu * grain)[:, None]
            bas, haut = (milieu, haut) if ecart_normales(mieux, g, z)[0] < vise else (bas, milieu)
    return mieux.astype(np.float32), g


# ------------------------------------------------------------------------------------------------ rendu (carte NVIDIA)

def moteur():
    """Le traceur, ou une erreur claire."""
    try:
        import torch

        assert torch.cuda.is_available(), "aucune carte CUDA"
        from labo.sim2 import traceur

        return traceur
    except Exception as e:
        raise SystemExit(f"rendu impossible ici ({type(e).__name__} : {e}). Il faut une carte NVIDIA avec OptiX, mitsuba 3.10 et drjit 1.6 (groupe `simulateur` de pyproject.toml).") from e


def verifier_machine(rec, dome, nom=""):
    """Avant de compter des heures de carte : tout ce qui manque, d'un coup. Une scellée ne dit que combien de matières manquent."""
    from labo.sim2.mesurees import dossier

    manque = []
    for x in rec["matieres"].values():
        if "mesuree" in x:
            f = dossier() / (x["mesuree"] + (".npz" if x["mesuree"].startswith("axf") else ".btf"))
            if not f.exists():
                manque.append("une matière mesurée" if scellee(nom) else f"{f}  (à copier de ~/matseg/e230/btf ou ~/matseg/donnees/axf_propre)")
    if not Path(dome).exists():
        manque.append(f"{dome}  (dépôt Xelema/materials-segmentation, martine/calibration/lights.tar)")
    try:
        import skimage  # noqa: F401
    except ImportError:
        manque.append("scikit-image  (uv pip install scikit-image)")
    if manque:
        raise SystemExit("il manque :\n  " + "\n  ".join(manque))


def nommer(nom, choix):
    """(jeu, objet) pour les lettres (lampes, maillage, photos, poses)."""
    l = "".join(choix)
    return ("juge230" + l[0], nom + l[0]) if len(set(l)) == 1 else ("juge230x", f"{nom}_x{l}")


def tracer_image(T, sc, R, C, f, c, L, pixels, spp, graine):
    """Image exacte [L, N, 3] aux `pixels`, à multiplier par le carré de la distance où un blanc parfait doit valoir 1."""
    import torch

    from labo.sim2 import mesurees as B

    t = lambda x: torch.as_tensor(np.asarray(x), dtype=torch.float32, device=CARTE)
    n, p, I0 = len(pixels), t(pixels), 31_500.0  # le niveau des LED de MARTINE, auquel le traceur borne ses points blancs
    vue = torch.zeros(n, dtype=torch.long)
    camera = dict(R=t(R)[None], C=t(C)[None], focale=float(f), centre=(float(c[0]), float(c[1])))
    vers = t(-L / np.linalg.norm(L, axis=1, keepdims=True))
    y, _ = T.tracer_net(sc, spp=spp, graine=graine, strate=True, flou=0.4, pixels=p, vue=vue, led_p=t(L)[None], led_a=vers[None], mu=torch.zeros(len(L), device=CARTE), I0=torch.full((len(L),), I0, device=CARTE), **camera)
    if B.presentes(sc.desc):
        avant, B.charger = B.charger, charger_mesuree
        try:
            y = y * B.facteur(sc, camera["R"], camera["C"], camera["focale"], camera["centre"], t(L)[None], p, vue, flou=0.4, graine=graine)
        finally:
            B.charger = avant
    return (y * math.pi / I0).permute(1, 0, 2).cpu().numpy()


def rendre(nom, rec, z, app, choix, sortie, dome, spp=64, essai=False):
    """Une chaussure sous un appareil. `choix` : (lampes, maillage, photos, poses), chacun « a » ou « b »."""
    from PIL import Image

    from labo.reel.btf2012 import ecrire_exr, ecrire_ply

    T, t0 = moteur(), time.time()
    import torch

    pl, pm, pp, po = app[choix[0]]["lampes"], app[choix[1]]["maillage"], app[choix[2]]["photos"], app[choix[3]]["poses"]
    numero = int(nom[1:3])
    pl, pm = {**pl, "graine": pl.get("graine", 0) + numero}, {**pm, "graine": pm["graine"] + numero}
    P, centre = poses(np.asarray(z["v"], float), {**po, "mm_px": rec.get("mm_px", {}).get(choix[3], po["mm_px"])}, 100 * ord(choix[3]) + numero)
    L, reference = lampes(pl, P, centre, dome), REF_A if pp["genre"] == "martine" else REF_B
    garder = list(range(len(P)))
    if essai:
        garder, L, spp = garder[:2], L[:, ::8], 8
    force = intensites(pl, L.shape[1]) if pp["genre"] != "martine" else None
    support = {**pl["support"], "z": -0.05} if pl.get("support") else None
    empreinte = hashlib.sha256(json.dumps([rec, pl, pm, pp, po, spp, essai, L.shape], sort_keys=True).encode()).hexdigest()[:16]
    (sortie / "images").mkdir(parents=True, exist_ok=True), (sortie / "masques").mkdir(exist_ok=True), (sortie / "faites").mkdir(exist_ok=True)
    if (sortie / "faites/empreinte").exists() and (sortie / "faites/empreinte").read_text() != empreinte:
        raise SystemExit(f"{sortie} vient d'une autre recette ou d'autres réglages : l'effacer d'abord")
    (sortie / "faites/empreinte").write_text(empreinte)
    desc, geo = scene(rec, z, support)
    sc = T.Scene(desc, geo)
    from labo.sim2 import mesurees as B
    from labo.sim2.mesurer import couverture

    B.preparer(sc)

    if not (sortie / "maillage.ply").exists():
        if pm["genre"] == "scan":
            v, f = scanner(z, pm)
        else:
            def premier(o, d):
                i, t = sc.maillage_objet.premier(torch.as_tensor(np.ascontiguousarray(o), dtype=torch.float32, device=CARTE), torch.as_tensor(np.ascontiguousarray(d), dtype=torch.float32, device=CARTE))
                return i.cpu().numpy(), t.cpu().numpy()

            v, f = reconstruire(z, premier, pm)
        ecrire_ply(sortie / "maillage.ply", v, f)
        deg, mm = ecart_normales(v, f, z)
        cote = float(np.sqrt(aires(v.astype(float), f).mean() * 4 / math.sqrt(3)))
        (sortie / "faites/maillage.json").write_text(json.dumps({"faces": len(f), "arete_mm": round(cote, 3), "ecart_normales_deg": round(deg, 2), "ecart_mm": round(mm, 3)}))
        dire(nom, f"maillage donné en {time.time() - t0:.0f} s", f"{len(f)} faces de {cote:.2f} mm, normales à {deg:.1f} degrés")

    t = lambda x: torch.as_tensor(np.asarray(x), dtype=torch.float32, device=CARTE)
    ref2 = reference**2

    def image(k, pas=1, rayons=None):
        K, R, C, (h, w) = P[k]
        m = couverture(sc, t(R), t(C), float(K[0, 0]), (float(K[0, 2]), float(K[1, 2])), w, h).cpu().numpy()
        y, x = np.nonzero(m)
        y, x = y[::pas], x[::pas]
        return m, y, x, tracer_image(T, sc, R, C, K[0, 0], K[:2, 2], L[k], np.stack([x, y], 1), rayons or spp, 1000 * numero + k) * ref2

    exposition = 1.0
    if pp["genre"] != "martine":  # fixée une fois pour l'objet, sur quelques poses lues de loin en loin
        g = sortie / "faites/exposition.json"
        if not g.exists():
            x = np.concatenate([(image(k, 41, 16)[3] * force[:, None, None]).max(-1).ravel() for k in garder[:: max(1, len(garder) // 4)]])
            g.write_text(json.dumps(float(1 / np.quantile(x[x > 1e-4], 1 - pp["coupes"]))))
        exposition = json.loads(g.read_text())
    coupe = None
    with ThreadPoolExecutor(8) as ex:
        for k in garder:
            fini = sortie / f"faites/pose_{k:02d}.json"
            if fini.exists():
                continue
            t1 = time.time()
            m, y, x, exacte = image(k)
            K, R, C, (h, w) = P[k]
            pile = np.zeros((len(exacte), h, w, 3), np.float32)
            pile[:, y, x] = exacte
            pile, coupe = photographier(pile, pp, 1000 * numero + k, exposition, force)
            pile = np.where(m[None, ..., None], pile, 0)
            (sortie / f"images/vue_{k:03d}").mkdir(exist_ok=True)
            noms = [f"images/vue_{k:03d}/lampe_{j:02d}.exr" for j in range(len(pile))]
            list(ex.map(lambda q: ecrire_exr(sortie / q[0], q[1]), zip(noms, pile)))
            Image.fromarray(m.astype(np.uint8) * 255).save(sortie / f"masques/vue_{k:03d}.png")
            part = float(((pile >= 0.995 * coupe[:, None, None]).any(-1) & m).sum() / (m.sum() * len(pile)))
            fini.write_text(json.dumps({"K": K.tolist(), "R": R.tolist(), "C": C.tolist(), "images": noms, "masque": f"masques/vue_{k:03d}.png", "lumieres": L[k].tolist(), "coupe": coupe.tolist(), "part_coupee": part}))
            dire(nom, f"pose {k + 1}/{len(P)} en {time.time() - t1:.1f} s", f"{len(y)} pixels, {100 * part:.2f} % de lectures coupées")
    if not all((sortie / f"faites/pose_{k:02d}.json").exists() for k in garder):
        return
    vues = [json.loads((sortie / f"faites/pose_{k:02d}.json").read_text()) for k in garder]
    a = angles_camera(L[garder], [P[k] for k in garder], centre)
    contenu = {"source": "juge230, synthèse", "unite": "mm", "gamma": 1.0, "distance_reference": reference, "maillage": "maillage.ply", "coupe": vues[0]["coupe"], "part_coupee": float(np.mean([x.pop("part_coupee") for x in vues])),
               "choix": dict(zip(("lampes", "maillage", "photos", "poses"), choix)), "angles_lampe_camera": [round(float(q), 1) for q in np.quantile(a, [0, 0.5, 1])]}
    for x in vues:
        x.pop("coupe")
    if support:  # l'appareil sait où est son plateau, comme `charger_scene` le déduit des caméras de MARTINE
        contenu |= {"haut": [0.0, 0.0, 1.0], "sol": support["z"]}
    (sortie / "objet.json").write_text(json.dumps(contenu | {"poses": vues}))
    dire(nom, f"fini en {time.time() - t0:.0f} s", str(sortie), contenu["part_coupee"])


# ------------------------------------------------------------------------------------------------ vérité

def etiqueter(premier, e, P, masque_, cote=3):
    """Matière de chaque pixel (0 dehors, 255 incertain), et pixels purs : celle que montrent le plus de points du pixel. `premier` en numpy, `e` : étiquette par face de l'objet."""
    K, R, C, (h, w) = P
    y, x = np.nonzero(masque_)
    votes = np.zeros((len(y), 256), np.int16)
    for a in range(cote):
        for b in range(cote):
            q = np.stack([x + (a + 0.5) / cote - 0.5, y + (b + 0.5) / cote - 0.5, np.ones(len(x))], 1) @ np.linalg.inv(K).T @ R.T
            q /= np.linalg.norm(q, axis=1, keepdims=True)
            i, _ = premier(np.broadcast_to(C, q.shape), q)
            ok = np.flatnonzero((i >= 0) & (i < len(e)))
            votes[ok, e[i[ok]]] += 1
    votes[:, 0] = 0
    carte, purs = np.zeros((h, w), np.uint8), np.zeros((h, w), np.uint8)
    carte[y, x] = np.where(votes.sum(1) > 0, votes.argmax(1), INCERTAIN)
    purs[y, x] = 255 * ((votes.max(1) == cote * cote) & (votes[:, INCERTAIN] == 0))
    return carte, purs


def verite(nom, rec, z, sortie, premier):
    """Écrit `verite/` : une carte par pose, une étiquette par point de la vraie surface et par face du maillage donné."""
    from PIL import Image
    from scipy.spatial import cKDTree

    from affinite_contexte.lecture import lire_ply

    contenu = json.loads((sortie / "objet.json").read_text(encoding="utf-8"))
    e, d = np.asarray(z["e"]).astype(int), sortie / "verite"
    d.mkdir(exist_ok=True)
    noms, vus = etiquettes(rec)[1], np.zeros(256, int)
    for k, p in enumerate(contenu["poses"]):
        m = np.asarray(Image.open(sortie / p["masque"])) > 127
        carte, purs = etiqueter(premier, e, (np.array(p["K"]), np.array(p["R"]), np.array(p["C"]), m.shape), m)
        (g := d / "d8" / f"pose_{k:02d}").mkdir(parents=True, exist_ok=True)
        Image.fromarray(carte).save(g / "materiau.png"), Image.fromarray(purs).save(g / "purete.png")
        vus += np.bincount(carte.ravel(), minlength=256)
    points, i = tirer_points(z["v"], z["f"], 1_000_000)
    n = normales_faces(np.asarray(z["v"], float), z["f"])[i]
    np.save(d / "points.npy", points.astype(np.float32)), np.save(d / "normales.npy", n.astype(np.float32)), np.save(d / "materiau_points.npy", e[i].astype(np.uint8))
    v, f = lire_ply(sortie / contenu["maillage"])
    c = v[f].astype(float).mean(1)
    q, j = cKDTree(points).query(c, distance_upper_bound=2.0)
    de_face = np.where(np.isfinite(q), e[i][np.minimum(j, len(points) - 1)], INCERTAIN)
    np.save(d / "materiau_faces.npy", de_face.astype(np.uint8))
    total = vus[1:].sum()
    legende = [{"id": k, "nom": a, "part": round(float(vus[k + 1] / total), 4)} for k, a in enumerate(noms)]
    (d / "materiaux.json").write_text(json.dumps({"materiaux": legende, "incertain": round(float(vus[INCERTAIN] / total), 4), "note": "materiau.png et materiau_*.npy : 0 dehors, id + 1, 255 incertain"}, ensure_ascii=False, indent=1), encoding="utf-8")
    dire(nom, f"vérité, {len(contenu['poses'])} poses", ", ".join(f"{x['nom']} {100 * x['part']:.1f} %" for x in legende))


# ------------------------------------------------------------------------------------------------ images à regarder

def palette(n):
    import colorsys

    return np.array([colorsys.hsv_to_rgb((k * 0.618) % 1, 0.9 if k % 2 else 0.55, 0.95 if k % 3 else 0.6) for k in range(n)])


def points_images(v, f, c, az, el, W=420, H=300, n=700_000):
    """Vue sans lumière d'un maillage, par des points : assez pour reconnaître les pièces, sans lancer de rayon."""
    p, i = tirer_points(v, f, n)
    a, e = math.radians(az), math.radians(el)
    vers = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
    x = np.cross([0, 0, 1.0], vers)
    x /= np.linalg.norm(x)
    y = np.cross(vers, x)
    X, Y = p @ x, p @ y
    k = 0.95 * min(W / np.ptp(X), H / np.ptp(Y))
    px, py = ((X - (X.max() + X.min()) / 2) * k + W / 2).astype(int).clip(0, W - 1), (H / 2 - (Y - (Y.max() + Y.min()) / 2) * k).astype(int).clip(0, H - 1)
    o = np.argsort(p @ vers)
    l = 0.35 + 0.65 * np.abs(normales_faces(np.asarray(v), f)[i] @ (vers * 0.8 + y * 0.6))
    im = np.ones((H, W, 3))
    im[py[o], px[o]] = (c[i] * l[:, None])[o]
    return (im.clip(0, 1) * 255).astype(np.uint8)


ANGLES_VUS = ((20, 18), (200, 40), (110, -25))


def rangee(v, f, images, noms, titre):
    """Une ligne de planche : des vues, puis la légende."""
    from PIL import Image, ImageDraw

    L = Image.new("RGB", (sum(i.shape[1] for i in images) + 300, max(max(i.shape[0] for i in images), 14 * len(noms) + 24)), "white")
    x = 0
    for i in images:
        L.paste(Image.fromarray(i), (x, 0))
        x += i.shape[1]
    d = ImageDraw.Draw(L)
    d.text((4, 4), titre, fill=(0, 0, 0))
    for k, (nom, c) in enumerate(noms):
        d.rectangle([x + 4, 5 + 14 * k, x + 15, 16 + 14 * k], fill=tuple(int(255 * q) for q in c))
        d.text((x + 20, 4 + 14 * k), nom.encode("latin-1", "replace").decode("latin-1")[:44], fill=(0, 0, 0))
    return L


def coller(lignes, chemin):
    from PIL import Image

    T = Image.new("RGB", (max(l.width for l in lignes), sum(l.height for l in lignes)), "white")
    y = 0
    for l in lignes:
        T.paste(l, (0, y))
        y += l.height
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    T.save(chemin, quality=88)


def apercu(nom, rec, z):
    """Couleurs de la recette, puis étiquettes."""
    E, (de, noms) = entrees(rec), etiquettes(rec)
    teinte = np.array([rec["matieres"][m]["couleurs"][c] for m, c in E]) ** (1 / 2.2)
    P = np.vstack([palette(len(noms) + 1)[1:], [[0.2, 0.2, 0.2]]])
    l = np.where(np.asarray(z["e"]) == INCERTAIN, len(noms), np.asarray(z["e"]).astype(int) - 1)
    ims = [points_images(z["v"], z["f"], teinte[z["m"]], *a) for a in ANGLES_VUS[:2]] + [points_images(z["v"], z["f"], P[l], *a) for a in ANGLES_VUS]
    part = np.bincount(l, aires(np.asarray(z["v"], float), z["f"]), len(noms) + 1)
    return rangee(z["v"], z["f"], ims, [(f"{n} {100 * part[k] / part.sum():.1f} %", P[k]) for k, n in enumerate([*noms, "incertain"])], f"{nom} {rec['type']}, {len(z['f'])} faces")


def planche_rendue(nom, dossiers, vues=(0, 7, 15)):
    """Par appareil : la photo moyenne, une lampe seule, et la vérité."""
    from PIL import Image

    from affinite_contexte.lecture import lire_exr

    lignes = []
    for d in dossiers:
        c = json.loads((d / "objet.json").read_text(encoding="utf-8"))
        for k in [k for k in vues if k < len(c["poses"])]:
            p = c["poses"][k]
            pile = np.stack([lire_exr(d / x) for x in p["images"]])
            m = np.asarray(Image.open(d / p["masque"])) > 127
            une = pile[int(np.argsort(pile.mean((1, 2, 3)))[int(0.7 * len(pile))])]
            ims = [(255 * np.clip(x / max(1e-6, np.quantile(x[m], 0.985)), 0, 1) ** (1 / 2.2)).astype(np.uint8) for x in (pile.mean(0), une)]
            v = d / f"verite/d8/pose_{k:02d}/materiau.png"
            if v.exists():
                carte = np.asarray(Image.open(v)).astype(int)
                ims.append((255 * np.vstack([[0, 0, 0], palette(255)[1:], [0.35, 0.35, 0.35]])[carte]).astype(np.uint8))
            petits = [np.asarray(Image.fromarray(x).resize((420, max(1, round(420 * x.shape[0] / x.shape[1]))))) for x in ims]
            lignes.append(rangee(None, None, petits, [], f"{d.name} vue {k}"))
    return lignes


# ------------------------------------------------------------------------------------------------ commandes

def principal(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("action", choices=("controler", "pieces", "preparer", "voisins", "apercu", "essai", "rendre", "verite", "planche"))
    a.add_argument("noms", nargs="*", help="c01, c02... Rien : toutes les recettes du fichier")
    a.add_argument("--recettes", type=Path)
    a.add_argument("--machine", type=Path, help="racine des listes de modèles de la machine (~/s)")
    a.add_argument("--maillages", type=Path, help="dossier des <nom>.npz")
    a.add_argument("--sortie", type=Path, default=os.environ.get("MATERIALS_SEG_DATA"))
    a.add_argument("--dome", type=Path, help="anisotropic.json de MARTINE")
    a.add_argument("--planche", type=Path)
    a.add_argument("--appareil", nargs="+", choices="ab", default=["a", "b"])
    for x in ("lampes", "maillage", "photos", "poses"):
        a.add_argument("--" + x, choices="ab", help="celui-là seul change")
    a.add_argument("--spp", type=int, default=64)
    a.add_argument("--morceaux", nargs="*", default=[], help="pour `pieces` : motifs des pièces à couper en morceaux connexes")
    a.add_argument("--essai", action="store_true", help="rendu très court, dans un dossier `essai`")
    o = a.parse_args(argv)
    if o.action == "pieces":
        lignes = []
        for g in o.noms:
            v, f, uv, piece, noms = lire_glb(g)
            piece, noms = morceaux(v, f, piece, noms, o.morceaux)
            part = np.bincount(piece, aires(v, f), len(noms))
            ici = [k for k in np.argsort(-part) if part[k] > 0]
            for r, k in enumerate(ici):
                print(f"{r:3d} {100 * part[k] / part.sum():6.2f} % {int((piece == k).sum()):7d} faces  {noms[k]}")
            C = np.zeros((len(noms), 3))
            C[ici] = palette(len(ici))
            tour = 0 if np.ptp(v[:, 1]) >= np.ptp(v[:, 0]) else 90
            lignes.append(rangee(v, f, [points_images(v, f, C[piece], x + tour, y) for x, y in ANGLES_VUS], [(f"{r} {noms[k]}", C[k]) for r, k in enumerate(ici[:40])], Path(g).stem))
        return coller(lignes, o.planche) if o.planche else None
    livre = lire_recettes(o.recettes)
    recettes, app = livre["chaussures"], livre["appareils"]
    noms = o.noms or sorted(recettes)
    if inconnus := set(noms) - set(recettes):
        raise SystemExit(f"{sorted(inconnus)} absents de {o.recettes or RECETTES} (les scellées demandent --recettes)")
    if o.action == "controler":
        appris, tissus = modeles_appris(o.machine), matieres_apprises()
        r = fautes(recettes, appris, tissus)
        print("\n".join(r) if r else f"{len(recettes)} recettes sans faute, face à {len(appris)} modèles et {len(tissus)} matières mesurées déjà vus")
        raise SystemExit(bool(r))
    ou = o.maillages or dossier_maillages(o.recettes)
    if o.action == "preparer":
        ou.mkdir(parents=True, exist_ok=True)
        for n in noms:
            t0, z = time.time(), preparer(recettes[n])
            np.savez_compressed(ou / f"{n}.npz", **z)
            dire(n, f"{time.time() - t0:.0f} s", f"{len(z['f'])} faces, dépliage de l'auteur sur {100 * z['deplie']:.0f} % de la surface")
        return None
    if o.action == "voisins":
        for n in noms:
            print(n)
            for (x, y), (reflet, relief, duvet, avis) in sorted(ecarts(recettes[n]).items(), key=lambda q: q[1][3]):
                print(f"   {avis:10s} {x} / {y} : reflet {reflet}, relief {relief}, duvet {duvet}")
        return None
    charger = lambda n: {k: x for k, x in np.load(ou / f"{n}.npz").items()}
    if o.action == "apercu":
        return coller([apercu(n, recettes[n], charger(n)) for n in noms], o.planche)
    if o.sortie is None:
        raise SystemExit("donner MATERIALS_SEG_DATA ou --sortie")
    racine, essai = Path(o.sortie), o.essai or o.action == "essai"
    if essai:
        racine = racine / "essai"
    ouvert = "juge230" in os.environ.get("PREUVES_OUVERTES", "")
    if o.action == "planche" and any(map(scellee, noms)) and not ouvert:
        raise SystemExit('les scellées ne se regardent pas sans PREUVES_OUVERTES="juge230"')
    dome, lignes = o.dome or Path(o.sortie) / "martine/calibration/lights/anisotropic.json", []
    for n in noms:
        for x in o.appareil:
            choix = tuple(getattr(o, q) or x for q in ("lampes", "maillage", "photos", "poses"))
            jeu, objet = nommer(n, choix)
            d = racine / jeu / objet
            if o.action in ("rendre", "essai"):
                verifier_machine(recettes[n], dome, n)
                rendre(n, recettes[n], charger(n), app, choix, d, dome, o.spp, essai)
            if o.action in ("rendre", "essai", "verite") and (d / "objet.json").exists() and (o.action == "verite" or not (d / "verite/materiaux.json").exists()):
                import torch

                z = charger(n)
                M = moteur().Maillage(z["v"], z["f"])
                t = lambda q: torch.as_tensor(np.ascontiguousarray(q), dtype=torch.float32, device=CARTE)
                verite(n, recettes[n], z, d, lambda p, q: tuple(k.cpu().numpy() for k in M.premier(t(p), t(q))))
            if o.action == "planche":
                lignes += planche_rendue(n, [d])
    return coller(lignes, o.planche) if lignes else None


if __name__ == "__main__":
    principal()
