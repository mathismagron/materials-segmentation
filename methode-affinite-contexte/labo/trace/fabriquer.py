"""Scènes d'entraînement à rendre par Cycles : les formes et la loi des matières du simulateur, avec un vrai transport de lumière.

python -m labo.trace.fabriquer <dossier> <debut> <fin> [--glb <dossier de modèles>]
Écrit `<dossier>/<n>/geo.npz` (maillage, réflectance aux coins, matière par face) et `scene.json` (caméras, LED, matières, support).
Rien ne vient du banc ni de MARTINE. Les modèles d'Objaverse repris par une scène d'évaluation sont exclus.
"""

import argparse
import json
import math
import random
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

from affinite_contexte.descripteurs import normer
from affinite_contexte.geometrie_sim import Forme
from affinite_contexte.maillages import EXCLUS, FormeGardee, a_part, lire_glb
from affinite_contexte.simulateur import _direction, _dispositif, _regard, _resolu, tirer_matieres

GRAINE = 5 * 10**8
FACES_MAX = 700_000
# Paires de récipients, même forme et même dispositif : le numéro pair n'a qu'une matière, le numéro impair en a une autre à l'intérieur
JUMEAUX = ((60000, 70000), (96000, 97000))


def mailler(forme, n=176):
    """Maillage d'une forme du simulateur : isosurface, puis sommets ramenés sur la surface."""
    from skimage.measure import marching_cubes

    r = forme.rayon
    u = torch.linspace(-r, r, n)
    d = torch.cat([forme.distances(torch.stack(torch.meshgrid(x, u, u, indexing="ij"), -1).reshape(-1, 3))[0]
                   for x in u.split(8)]).view(n, n, n)
    if not (d.min() < 0 < d.max()):
        return None
    v, f, _, _ = marching_cubes(d.numpy(), 0.0, spacing=(2 * r / (n - 1),) * 3)
    v = torch.as_tensor(v.copy(), dtype=torch.float32) - r
    for _ in range(3):
        v = v - forme.distances(v)[0][:, None] * forme.normales(v)
    return v.numpy(), f.copy(), None  # faces vers l'extérieur, comme les vrais modèles


def decouper(v, f, nn, piece, cote):
    """Coupe les grands triangles, pour poser des zones de matière et des variations lisses sur les faces."""
    from trimesh.remesh import subdivide_to_size

    x = np.hstack([v, 1e-4 * nn])
    x, f2, i = subdivide_to_size(x, f, cote, max_iter=12, return_index=True)
    return x[:, :3], f2, x[:, 3:] * 1e4, piece[i]


def distance_aretes(v, f, angle=30.0):
    """Distance d'un point à l'arête vive ou à la limite de pièce la plus proche, d'après des points posés sur ces arêtes. Rien s'il n'y en a pas."""
    import trimesh
    from scipy.spatial import cKDTree

    m = trimesh.Trimesh(v, f, process=False)
    m.merge_vertices(merge_tex=True, merge_norm=True)
    vives = m.face_adjacency_edges[m.face_adjacency_angles > math.radians(angle)]
    if len(vives) < 8:
        return None
    a, b = m.vertices[vives[:, 0]], m.vertices[vives[:, 1]]
    k = np.minimum(np.ceil(np.linalg.norm(b - a, axis=1) / 0.7).astype(int) + 1, 60)
    i = np.repeat(np.arange(len(a)), k)
    u = np.concatenate([np.linspace(0, 1, n) for n in k])[:, None]
    arbre = cKDTree(a[i] * (1 - u) + b[i] * u)
    return lambda X: torch.as_tensor(arbre.query(X.numpy(), distance_upper_bound=8.0)[0], dtype=torch.float32)


def cavites(v, f, g, n=30_000, rayons=32):
    """Part de l'hémisphère bouchée par l'objet en tout point de la surface, lue au centre de face le plus proche. Sert à poser une matière à l'intérieur."""
    from scipy.spatial import cKDTree

    from affinite_contexte.lecture import Rayons

    ray = Rayons(v.astype(np.float32), f.astype(np.int32), fils=2)
    i = torch.randperm(len(f), generator=g)[:n].numpy()
    p, m = v[f[i]].mean(1), ray.normales(i)
    d = torch.randn(len(i), rayons, 3, generator=g).numpy()
    d = m[:, None] + 0.999 * d / np.linalg.norm(d, axis=2, keepdims=True)
    d = (d / np.linalg.norm(d, axis=2, keepdims=True)).reshape(-1, 3)
    touche = (ray.premier(np.repeat(p + 0.1 * m, rayons, 0), d)[0] >= 0).reshape(-1, rayons).mean(1)
    arbre = cKDTree(p)
    _, k = arbre.query(p, 12)  # lissé sur les voisins de même orientation
    meme = (m[k] * m[:, None]).sum(2) > 0.5
    part = (touche[k] * meme).sum(1) / meme.sum(1).clip(1)
    return part, lambda X: torch.as_tensor(part[arbre.query(X.numpy())[1]], dtype=torch.float32)


def zone_fine(alea, g, P, taille, pas, aretes):
    """Une zone mince ou éparse, large de 1 à 8 cellules lues : liseré d'arête, treillis, anneaux ou visserie. Les simples coupes n'en donnent presque pas."""
    w = math.exp(alea.uniform(math.log(1.5), math.log(12))) * pas
    centre = P[alea.randrange(len(P))]
    genre = alea.choices(["lisere", "treillis", "anneaux", "visserie"], [0.45 if aretes else 0.0, 0.2, 0.15, 0.2])[0]
    boite = taille * alea.uniform(0.4, 2.0)
    if genre == "lisere":
        return lambda X, i: (aretes(X) < w / 2) & ((X - centre).norm(dim=-1) < boite)
    n = normer(torch.randn(2, 3, generator=g))
    if genre == "treillis":
        espace, k = w * alea.uniform(3, 9), alea.choice([1, 1, 2])
        return lambda X, i: ((torch.remainder((X - centre) @ n[:k].T, espace) < w).any(-1)) & ((X - centre).norm(dim=-1) < boite)
    if genre == "anneaux":
        rayons = taille * (0.15 + 0.9 * torch.rand(alea.randint(1, 4), generator=g))
        return lambda X, i: (((X - centre).norm(dim=-1)[..., None] - rayons).abs() < w / 2).any(-1)
    C = P[torch.randint(len(P), (alea.randint(5, 30),), generator=g)]
    return lambda X, i: torch.cdist(X, C).amin(-1) < 1.5 * w


def geometrie(alea, g, glb, origine=False, part=0.72):
    """Sommets (mm, axe z vers le haut), faces, normales de sommets ou rien, pièce par face, forme pour la loi des matières."""
    if glb and alea.random() < part:
        chemin = alea.choice(glb)
        v, f, nn, piece = lire_glb(chemin, alea, origine)
        if not 200 <= len(f) <= FACES_MAX or not np.isfinite(v).all():
            return None
        taille = math.exp(alea.uniform(math.log(30), math.log(110)))
        c = (v.min(0) + v.max(0)) / 2
        v = (v - c) * (1.25 * taille / np.linalg.norm(v - c, axis=1).max())
        a = alea.uniform(0, 2 * math.pi)
        R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.0]])
        v, nn = v @ R.T, nn @ R.T
        v, f, nn, piece = decouper(v, f, nn, piece, max(0.9, taille / 60))
        if len(f) > 2 * FACES_MAX:
            return None
        forme = FormeGardee(taille, int(piece.max() + 1))
        return v, f, nn, piece, forme, Path(chemin).stem
    creux = alea.random() < 0.4  # récipients : bols, vases, pots, au fond et à la paroi visibles
    for _ in range(60):
        forme = Forme(alea, g, "cpu")
        if not creux or forme.genre == "revolution" and forme.pieces[0][3][2] > 0:
            break
    m = mailler(forme)
    if m is None:
        return None
    v, f, _ = m
    centre = torch.as_tensor(v[f].mean(1), dtype=torch.float32)
    # Arêtes vives : la normale de face, sauf si la surface est lisse à cet endroit
    return v, f, None, forme.piece(centre).numpy(), forme, forme.genre


def tuile_relief(r, k, g):
    """Carte de hauteur (mm) qui se répète, et son côté en mm. Mêmes motifs que `Relief`."""
    cotes = 16 if r.genre in ("bosses", "cuir", "stries") else 8
    n = 1024 if cotes == 16 else 512
    L = cotes * r.p
    u = torch.arange(n) / n * L
    x = torch.stack(torch.meshgrid(u, u, indexing="ij"), -1).reshape(-1, 2)
    if cotes == 16:  # ondes ramenées aux fréquences entières de la tuile
        pas = 2 * math.pi / L
        r = SimpleNamespace(genre=r.genre, p=r.p, a=r.a, k=(r.k / pas).round() * pas, phi=r.phi, R=r.R)
        from affinite_contexte.simulateur import Relief

        h = Relief.hauteur(r, x)
    else:
        h = r.hauteur(x @ r.R.T)
    return h.view(n, n).numpy().astype(np.float32), L


def cameras(alea, dist, n=8):
    """Une première direction, puis des vues à moins de 62 degrés d'elle, comme les choisit l'extraction."""
    d = [_direction(alea, "cpu", 10, 72)]
    while len(d) < n:
        c = _direction(alea, "cpu", 8, 80)
        a = [math.degrees(math.acos(max(-1.0, min(1.0, float(c @ x))))) for x in d]
        if 10 < a[0] < 62 and min(a) > (12 if len(d) < 5 else 7):
            d.append(c)
    return torch.stack([dist * alea.uniform(0.97, 1.03) * x for x in d])


def recipient(alea, g, glb):
    """Une forme creuse et ses caméras. L'intérieur fait 12 à 75 % de ce que voit la photo à découper."""
    from affinite_contexte.lecture import Rayons

    for _ in range(60):
        geo = geometrie(alea, g, glb, False, 0.4)
        if geo is None:
            continue
        v, f = geo[:2]
        part, ouverture = cavites(v, f, g, 8000)
        if not 0.06 < (part > 0.5).mean() < 0.7:
            continue
        dist = alea.uniform(480, 950) + geo[4].taille
        C = cameras(alea, dist)
        ray, i = Rayons(v.astype(np.float32), f.astype(np.int32), fils=2), torch.randperm(len(f), generator=g)[:3000].numpy()
        P, N, w = v[f[i]].mean(1), ray.normales(i), C[0].numpy() + v.mean(0) - v[f[i]].mean(1)
        r = np.linalg.norm(w, axis=1)
        w = w / r[:, None]
        poids = (w * N).sum(1).clip(0) * np.linalg.norm(np.cross(v[f[i, 1]] - v[f[i, 0]], v[f[i, 2]] - v[f[i, 0]]), axis=1)  # aire vue sur l'image
        poids[ray.occulte(P + 0.05 * N, w, r - 0.5)] = 0
        if 0.12 < (poids * (ouverture(torch.as_tensor(P, dtype=torch.float32)).numpy() > 0.5)).sum() / poids.sum().clip(1e-9) < 0.75:
            return geo, dist, C


def scene(n, glb):
    jumeau = n % 2 if any(a <= n < b for a, b in JUMEAUX) else None
    n0, n = n, n if jumeau is None else n // 2 * 2
    alea = random.Random(f"trace {n}")
    g = torch.Generator().manual_seed(GRAINE + n)
    alea_l = random.Random(f"loi {n}")  # à part, pour garder les autres tirages
    origine, fines = alea_l.random() < 0.4, alea_l.random() < 0.35
    if jumeau is None:
        geo = geometrie(alea, g, glb, origine, 1.0 if n >= 90100 else 0.72)  # contrôle : de 90000 à 90099 des formes, ensuite de vrais modèles
    else:
        geo = recipient(alea, g, glb)
    if geo is None:
        return None
    geo, dist, C = geo if jumeau is not None else (geo, None, None)
    v, f, nn, piece, forme, source = geo
    if dist is None:
        dist = alea.uniform(480, 950) + forme.taille
        C = cameras(alea, dist)
    cote = alea.randint(270, 410) if alea.random() < 0.7 else alea.randint(480, 800)  # pixels. Au-delà de 80 000 vus, une cellule en couvre plusieurs
    rayon = float(np.linalg.norm(v - v.mean(0), axis=1).max())
    cible = torch.as_tensor(v.mean(0), dtype=torch.float32)
    focale = cote / 2 / math.tan(math.asin(min(0.9, 1.03 * rayon / float(C.norm(dim=1).min()))))
    pos, axe, mu, I0 = _dispositif(alea, g, "cpu", dist, 36)
    par_reflet = alea_l.random() < 0.5
    if par_reflet:
        C2 = cameras_par_reflet(alea, g, v, f, v.mean(0), C[0].numpy(), pos.numpy())
        C = C if C2 is None else C2
    sol = float(v[:, 2].min()) - (alea.uniform(0, 3) if alea.random() < 0.5 else alea.uniform(0, 14))
    support = {"z": sol, "rayon": alea.choice([350.0, forme.taille * alea.uniform(1.2, 6)]),
               "albedo": math.exp(alea.uniform(math.log(0.015), math.log(0.6)))} if alea.random() < 0.75 else None
    disp = {"R": np.stack([_regard(c).numpy() for c in C]), "C": (C + cible).numpy(), "focale": focale, "led_pos": pos.numpy(), "led_axe": axe.numpy(),
            "mu": mu.numpy(), "I0": I0.numpy(), "support": support}
    desc, geo = habiller_geometrie(n, v, f, nn, piece, forme, source, disp, alea, cote, origine, fines, 0.4, jumeau)
    return {**desc, "n": n0, "jumeau": jumeau}, geo


def cameras_par_reflet(alea, g, v, f, cible, C0, leds, n=8, reserve=36, points=500):
    """La première caméra, puis celles d'une réserve qui montrent le plus de reflets nouveaux sur ce qu'elle voit : la règle de `labo/photos.py` (E055)."""
    from affinite_contexte.lecture import Rayons

    ray = Rayons((v - cible).astype(np.float32), f.astype(np.int32), fils=2)
    d0 = np.linalg.norm(C0)
    pool = [C0]
    while len(pool) < reserve:
        c = _direction(alea, "cpu", 8, 80).numpy()
        if np.degrees(np.arccos(np.clip(c @ C0 / d0, -1, 1))) < 78:
            pool.append(c * d0 * alea.uniform(0.97, 1.03))
    i = torch.randperm(len(f), generator=g)[: 6 * points].numpy()
    P, N = (v[f[i]].mean(1) - cible), ray.normales(i)

    def vu(c):
        w = c - P
        r = np.linalg.norm(w, axis=1)
        w = w / r[:, None]
        ok = (w * N).sum(1) > 0.05
        ok[ok] = ~ray.occulte(P[ok] + 0.05 * N[ok], w[ok], r[ok] - 0.5)
        return ok, w

    ici, _ = vu(C0)
    P, N = P[ici][:points], N[ici][:points]
    if len(P) < 50:
        return None
    H = []
    for c in pool:
        ok, w = vu(c)
        A = _regard(torch.as_tensor(c, dtype=torch.float32)).numpy()
        L = c + leds @ A.T - P[:, None]
        h = L / np.linalg.norm(L, axis=2, keepdims=True) + w[:, None]
        h /= np.linalg.norm(h, axis=2, keepdims=True)
        a = np.degrees(np.arccos(np.clip((h * N[:, None]).sum(2), -1, 1))).min(1)
        H.append(np.where(ok, a, 90))
    H, q = np.stack(H), [0]
    m = H[0].copy()
    while len(q) < n:
        s = [-1.0 if k in q else (np.minimum(m, H[k]) < 7).mean() + 0.3 * (np.minimum(m, H[k]) < 13).mean() for k in range(len(H))]
        q.append(int(np.argmax(s)))
        m = np.minimum(m, H[q[-1]])
    return torch.as_tensor(np.stack([pool[k] for k in q]), dtype=torch.float32)


def habiller_geometrie(n, v, f, nn, piece, forme, source, disp, alea, cote, origine=False, fines=False, part_dedans=0.4, jumeau=None):
    """Tire les matières d'une géométrie posée devant un dispositif donné. Rend la description et les tableaux que lit `rendre.py`."""
    alea_l, g = random.Random(f"zones {n}"), torch.Generator().manual_seed(GRAINE + n + 1)
    tri = torch.as_tensor(v[f], dtype=torch.float32)
    centre = tri.mean(1)
    piece_t = torch.as_tensor(piece, dtype=torch.long)
    pas = float(np.linalg.norm(disp["C"][0] - v.mean(0))) / disp["focale"]
    decor = SimpleNamespace(forme=forme, lot=SimpleNamespace(P=centre[torch.randperm(len(centre), generator=g)[:20000]], pas=pas))
    graine = GRAINE + 31 * n
    dedans = None
    if alea_l.random() < part_dedans or jumeau is not None:
        part, ouverture = cavites(v, f, g)
        if 0.06 < (part > 0.5).mean() < 0.7:
            seuil = alea_l.uniform(0.4, 0.65) if jumeau is None else alea_l.uniform(0.42, 0.55)
            dedans = lambda X, i: ouverture(X) > seuil
    alea_h, g_h = random.Random(graine), torch.Generator().manual_seed(graine)
    maille = isinstance(forme, FormeGardee)
    h = tirer_matieres(decor, alea_h, g_h, graine, par_piece=origine and maille)
    if jumeau is not None:
        while len(h.mats) < 2:
            graine += 1
            alea_h, g_h = random.Random(graine), torch.Generator().manual_seed(graine)
            h = tirer_matieres(decor, alea_h, g_h, graine)
        dehors, fines = alea_l.randrange(2), False
        h.peints[:] = [(lambda X, i: torch.ones(X.shape[:-1], dtype=torch.bool), dehors)] + [(dedans, 1 - dehors)] * jumeau
    elif dedans is not None and len(h.mats) > 1:
        h.peints.append((dedans, alea_l.randrange(len(h.mats))))
    if fines and len(h.mats) > 1:  # une fois sur quatre, la zone fine ne change que la couleur
        aretes = distance_aretes(v, f)
        for _ in range(alea_l.randint(1, 3)):
            z = zone_fine(alea_l, g_h, decor.lot.P, forme.taille, decor.lot.pas, aretes)
            if alea_l.random() < 0.25:
                h.motifs.append((z, alea_l.randrange(h.couleurs)))
            else:
                h.peints.append((z, alea_l.randrange(len(h.mats))))
    e, _, rho_c, f0_c = h.matiere(centre, piece_t)
    # Réflectance aux coins, lue un peu à l'intérieur de la face. Un coin qui tombe dans une autre matière prend la valeur du centre
    coins = (0.75 * tri + 0.25 * centre[:, None]).reshape(-1, 3)
    pc = piece_t.repeat_interleave(3)
    ec, mc, rho, f0 = h.matiere(coins, pc)
    _, m0, _, _ = h.matiere(centre, piece_t)
    ailleurs = ec != e.repeat_interleave(3)
    tri3 = lambda x: x.repeat_interleave(3, 0)
    rho = torch.where(ailleurs[:, None], tri3(rho_c), rho)
    f0 = torch.where(ailleurs[:, None], tri3(f0_c), f0)
    a1, a2 = (torch.where(ailleurs, tri3(m0[k]), mc[k]) for k in ("alpha", "alpha2"))
    presents = torch.unique(e)
    mats = []
    tuiles = {}
    for k in presents.tolist():
        m = h.mats[k]
        d = {c: (float(m[c]) if not isinstance(m[c], (list, tuple)) else m[c]) for c in
             ("metal", "w2", "sigma", "sheen", "vernis", "aniso", "enveloppe", "fond", "grain")}
        d["creux"] = float(m["relief"][3]) if m["relief"] else 0.0
        d["pente"] = m["relief"][2] * _resolu(m, pas) if m["relief"] else 0.0
        d["fin"] = m["relief"][2] ** 2 * (1 - _resolu(m, pas) ** 2) if m["relief"] else 0.0
        if m["enveloppe"] > 0:  # matière translucide : libre parcours moyen en mm
            d["sss_mm"] = math.exp(alea.uniform(math.log(0.3), math.log(5)))
        if h.reliefs[k] is not None:
            tuiles[f"relief{len(mats)}"], d["relief_mm"] = tuile_relief(h.reliefs[k], k, g)
        mats.append(d)
    liste = lambda x: np.asarray(x, float).tolist()
    desc = {"n": n, "source": source, "taille": forme.taille, "cote": int(cote), "focale": float(disp["focale"]), "cible": liste(v.mean(0)),
            **{c: liste(disp[c]) for c in ("R", "C", "led_pos", "led_axe", "mu", "I0")}, "support": disp["support"],
            **{c: disp[c] for c in ("taille_image", "centre_image", "cadres") if c in disp}, "mats": mats, "propre": bool(h.propre), "graine": graine % 2**31, "origine": origine and maille, "fines": fines and len(h.mats) > 1,
            "dedans": dedans is not None and len(h.mats) > 1}
    rang = torch.full((int(e.max()) + 1,), -1)
    rang[presents] = torch.arange(len(presents))
    geo = {"v": v.astype(np.float32), "f": f.astype(np.int32), "e": rang[e].numpy().astype(np.uint8), "rho": rho.numpy().astype(np.float16),
           "f0": f0.numpy().astype(np.float16), "r1": a1.sqrt().numpy().astype(np.float16), "r2": a2.sqrt().numpy().astype(np.float16), **tuiles}
    if nn is not None:
        geo["n"] = nn.astype(np.float32)
    return desc, geo


def modeles(dossier, exclus=(), controle=False):
    """Modèles d'entraînement : ni ceux des scènes d'évaluation, ni ceux gardés à part pour le contrôle en simulation."""
    hors = EXCLUS | set(exclus)
    return [str(c) for c in sorted(Path(dossier).rglob("*.glb")) if c.stem not in hors and a_part(c.stem) == controle]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("debut", type=int)
    p.add_argument("fin", type=int)
    p.add_argument("--glb", type=Path)
    p.add_argument("--exclus", type=Path, help="liste JSON d'identifiants à ne pas utiliser")
    p.add_argument("--part", default="0/1")
    p.add_argument("--avance", type=int, default=10**9, help="attend tant que plus de scènes ne sont pas encore rendues")
    a = p.parse_args()
    torch.set_num_threads(1 if a.part != "0/1" else 8)
    glb = modeles(a.glb, json.loads(a.exclus.read_text()) if a.exclus else (), a.debut >= 90000) if a.glb else []
    i, parts = map(int, a.part.split("/"))
    for n in range(a.debut + i, a.fin, parts):
        d = a.sortie / f"{n:05d}"
        if d.exists():
            continue
        while sum(not (x.parent / "rendu").exists() for x in a.sortie.glob("*/scene.json")) > a.avance:
            time.sleep(3)
        try:
            s = scene(n, glb)
        except Exception as x:
            print(n, type(x).__name__, x, flush=True)
            continue
        if s is None:
            continue
        d.mkdir(parents=True, exist_ok=True)
        np.savez(d / "geo.npz", **s[1])
        (d / "scene.tmp").write_text(json.dumps(s[0]))
        (d / "scene.tmp").rename(d / "scene.json")
        print(n, s[0]["source"][:10], "faces", len(s[1]["f"]), "K", len(s[0]["mats"]), flush=True)
