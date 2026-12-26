"""Décors du simulateur tirés de vrais modèles 3D : nervures, joints, vis, pièces rapportées, que des formes simples n'ont pas.

Les modèles viennent d'Objaverse 1.0 (https://objaverse.allenai.org, https://arxiv.org/abs/2212.08051), par les catégories
LVIS. Seule leur géométrie sert : ni couleur, ni texture, ni matière. Les modèles repris par le banc sont exclus. La
géométrie, les ombres et les rebonds se calculent une fois sur processeur et se gardent. L'habillage reste tiré à chaque pas.
"""

import gzip
import json
import math
import random
from dataclasses import fields
from pathlib import Path

import numpy as np
import torch

from .descripteurs import Lot, normer
from .simulateur import Decor, creer_decor

DEPOT = "allenai/objaverse"
EXCLUS = {"9310aa5cc17043949589a4eee7d08164", "2aff2683d357453ab534dc55f3edf735", "920ad62faa9d4aa48bc6e9535f3d07fe",
          "9b2d0dcb628e4457a709d52817eda679"}  # modèles de s10, s11, s13 et s14
PIECES_MAX = 60


class FormeMaille:
    """Un maillage au format attendu par le simulateur : tracé, normales lissées, normales de face, pièces."""

    def __init__(self, sommets, faces, normales, pieces, alea):
        from .lecture import Rayons

        self.taille = math.exp(alea.uniform(math.log(22), math.log(110)))
        c = (sommets.min(0) + sommets.max(0)) / 2
        r = np.linalg.norm(sommets - c, axis=1).max()
        self.sommets = ((sommets - c) * (1.25 * self.taille / r)).astype(np.float32)
        self.faces_, self.n_sommets, self.piece_face = faces.astype(np.int32), normales.astype(np.float32), pieces
        self.rayons = Rayons(self.sommets, self.faces_)
        self.pieces = [("maille",)] * int(pieces.max() + 1)
        self.rayon = 1.55 * self.taille

    def toucher(self, o, d, tmax, *_):
        f, t = self.rayons.premier(o.numpy(), d.numpy())
        t = torch.as_tensor(t, dtype=torch.float32)
        return torch.where(t < tmax, t, torch.inf), torch.as_tensor(f, dtype=torch.long)

    def tracer(self, o, d, tmax, *_):
        return self.toucher(o, d, tmax)[0]

    def normales_faces(self, contact):
        return torch.as_tensor(self.rayons.normales(contact.numpy()), dtype=torch.float32)

    def normales(self, p, contact):
        f = self.faces_[contact.numpy()]
        a, b, c = (self.sommets[f[:, i]].astype(np.float64) for i in range(3))
        q = p.numpy().astype(np.float64)
        aire = lambda u, v: np.linalg.norm(np.cross(u - q, v - q), axis=1)
        w = np.stack([aire(b, c), aire(c, a), aire(a, b)], 1)
        n = (self.n_sommets[f] * (w / w.sum(1, keepdims=True).clip(1e-12))[..., None]).sum(1)
        geo = self.rayons.normales(contact.numpy())
        s = np.sign((n * geo).sum(1, keepdims=True))
        n = np.where(np.linalg.norm(n, axis=1, keepdims=True) < 0.3, geo, n * np.where(s == 0, 1, s))
        return normer(torch.as_tensor(n, dtype=torch.float32))

    def piece(self, p, contact):
        return torch.as_tensor(self.piece_face[contact.numpy()], dtype=torch.long)


class FormeGardee:
    """Ce que l'habillage demande encore d'une forme dont la géométrie est déjà calculée."""

    def __init__(self, taille, n_pieces):
        self.taille, self.pieces = taille, [("maille",)] * n_pieces

    def faces(self, p, i):
        """Taches de couleur : des cubes de l'espace, numérotés au hasard par pièce."""
        c = torch.floor(p / (0.35 * self.taille)).long()
        return torch.remainder(c[..., 0] * 31 + c[..., 1] * 17 + c[..., 2] * 7, 97) + 97 * i


ANCIEN_SENS = False  # vrai : refait une scène d'avant la correction du sens des faces (`labo.trace.cibles`)


def accorder(v, f, n, angle=25.0):
    """Normales de sommet compatibles avec la géométrie : un coin dont la normale s'écarte de sa face de plus de `angle` degrés prend celle de la face.

    Les fichiers d'Objaverse portent les normales de leur auteur. Sur 10 % de la surface en moyenne, elles s'écartent de plus de 15 degrés de la forme :
    l'image montre alors un relief qu'aucun objet réel n'a, et l'extraction voit un reflet faux (E052). Rend aussi la part d'aire corrigée.
    """
    g = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    aire = np.linalg.norm(g, axis=1)
    g = g / aire[:, None].clip(1e-20)
    accord = (n[f] * g[:, None]).sum(2)
    faux = (np.abs(accord) if ANCIEN_SENS else accord) < math.cos(math.radians(angle))
    i, j = np.nonzero(faux)
    neufs, g_neufs = v[f[i, j]], g[i]
    f = f.copy()
    f[i, j] = len(v) + np.arange(len(i))
    return np.vstack([v, neufs]), f, np.vstack([n, g_neufs]), float((aire * faux.mean(1)).sum() / aire.sum())


def orienter(v, f, n, piece, rayons=20_000):
    """Faces tournées vers l'extérieur. Une face opposée à ses normales se rend noire dans Cycles, et une pièce à l'envers fausse les cavités.

    D'abord chaque face suit ses normales de sommet. Puis une pièce dont des rayons venus de tous côtés touchent surtout le dos est retournée."""
    from .lecture import Rayons

    croix = lambda f: np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    f, n = f.copy(), n.copy()
    contre = (n[f].sum(1) * croix(f)).sum(1) < 0
    f[contre] = f[contre][:, ::-1]
    h = np.random.default_rng(0)
    centre, taille = (v.min(0) + v.max(0)) / 2, np.linalg.norm(np.ptp(v, axis=0))
    u, w = h.normal(size=(rayons, 3)), h.uniform(-0.5, 0.5, (rayons, 3)) * np.ptp(v, axis=0)
    o = centre + taille * u / np.linalg.norm(u, axis=1, keepdims=True)
    d = centre + w - o
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    echelle = 100 / taille  # `Rayons` compte en mm
    i, _ = Rayons((v * echelle).astype(np.float32), f.astype(np.int32), fils=2).premier(o * echelle, d)
    d, i = d[i >= 0], i[i >= 0]
    dos = (croix(f[i]) * d).sum(1) > 0
    touches = np.bincount(piece[i], minlength=piece.max() + 1)
    retourner = (np.bincount(piece[i], dos, minlength=piece.max() + 1) > 0.6 * touches) & (touches > 20)
    ici = retourner[piece]
    f[ici] = f[ici][:, ::-1]
    n[np.unique(f[ici])] *= -1
    return f, n, float(contre.mean()), float(retourner[piece].mean())


def lire_glb(chemin, alea, origine=False):
    """Sommets, faces, normales de sommets et pièce de chaque face, axe Z vers le haut. `origine` : la pièce est la matière d'origine du modèle."""
    import trimesh
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    scene = trimesh.load(chemin, force="scene", process=False)
    vs, fs, ns, slots, decal = [], [], [], [], 0
    noms = {}
    for noeud in scene.graph.nodes_geometry:
        T, nom = scene.graph[noeud]
        g = scene.geometry[nom]
        if not hasattr(g, "faces") or not len(g.faces):
            continue
        vs.append(trimesh.transform_points(np.asarray(g.vertices, float), T))
        n = np.asarray(g.vertex_normals, float) @ np.linalg.pinv(T[:3, :3])
        ns.append(n / np.linalg.norm(n, axis=1, keepdims=True).clip(1e-9))
        fs.append(np.asarray(g.faces) + decal)
        decal += len(g.vertices)
        m = getattr(getattr(g, "visual", None), "material", None)
        slots.append(np.full(len(g.faces), noms.setdefault(getattr(m, "name", None) or nom, len(noms))))
    v, f, n, slot = np.vstack(vs), np.vstack(fs), np.vstack(ns), np.concatenate(slots)
    tourne = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])  # glTF a l'axe Y vers le haut
    v, n = v @ tourne, n @ tourne
    aire = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)
    ok = aire > 1e-14
    f, slot, aire = f[ok], slot[ok], aire[ok]
    if alea.random() < 0.7 and not origine:  # pièces : parties connexes de chaque matière du modèle. Sinon, ces matières elles-mêmes
        pas = np.ptp(v, axis=0).max() * 1e-5
        soude = np.unique(np.round(v / pas).astype(np.int64), axis=0, return_inverse=True)[1].reshape(-1)
        s = soude[f]
        e = coo_matrix((np.ones(2 * len(s)), (np.r_[s[:, 0], s[:, 1]], np.r_[s[:, 1], s[:, 2]])), shape=(soude.max() + 1,) * 2)
        comp = connected_components(e, directed=False)[1][s[:, 0]]
        piece = np.unique(np.stack([slot, comp], 1), axis=0, return_inverse=True)[1].reshape(-1)
    else:
        piece = np.unique(slot, return_inverse=True)[1]
    if not ANCIEN_SENS:
        f, n, *_ = orienter(v, f, n, piece)
    v, f, n, _ = accorder(v, f, n)
    ordre = np.argsort(-np.bincount(piece, aire))
    rang = np.empty(len(ordre), int)
    rang[ordre] = np.arange(len(ordre))
    return v, f, n, np.minimum(rang[piece], PIECES_MAX - 1)  # les plus petites parties forment une seule pièce : la visserie


CHAMPS_LOT = ("px", "cellule", "grille", "rep", "P", "Ng", "C", "Lp", "La", "mu", "I0", "axes", "cases")


def emballer(decor):
    """Décor réduit à des tableaux compacts, pour le disque et la mémoire du processeur."""
    b = {"taille": decor.forme.taille, "n_pieces": len(decor.forme.pieces), "lot": {}}
    for c in CHAMPS_LOT:
        v = getattr(decor.lot, c)
        b["lot"][c] = v.int() if v.dtype == torch.long else v
    b.update({c: getattr(decor.lot, c) for c in ("H", "W", "q", "pas")})
    for c in fields(Decor):
        if c.name in ("forme", "lot"):
            continue
        v = getattr(decor, c.name)
        if v is not None and v.dtype == torch.bool:
            v = (np.packbits(v.numpy()), tuple(v.shape))
        elif v is not None and v.dtype == torch.long:
            v = v.int()
        elif v is not None and c.name in ("N_g", "Ng_donnee"):
            v = v.half()
        b[c.name] = v
    return b


def deballer(b, dev):
    def lire(v):
        if isinstance(v, tuple):
            n = int(np.prod(v[1]))
            return torch.as_tensor(np.unpackbits(v[0], count=n)).view(v[1]).to(dev).bool()
        if v is None:
            return None
        v = v.to(dev)
        return v.long() if v.dtype == torch.int32 else v.float() if v.dtype == torch.float16 else v

    lot = Lot(H=b["H"], W=b["W"], q=b["q"], pas=b["pas"], Y=None, ok=None, Ya=None, oka=None, recu=None, ferme=None,
              touchees=None, **{c: lire(v) for c, v in b["lot"].items()})
    autres = {c.name: lire(b[c.name]) for c in fields(Decor) if c.name not in ("forme", "lot")}
    return Decor(forme=FormeGardee(b["taille"], b["n_pieces"]), lot=lot, **autres)


def a_part(nom):
    """Un modèle sur seize ne sert jamais à l'entraînement : il sert au contrôle."""
    return nom.startswith("f")


def nom_taille(R, q=None):
    return f"R{R}" + (f"q{q}" if q else "")


def reunir(dossier, taille):
    """Un seul fichier pour tous les décors d'une taille : mille petits fichiers prennent plusieurs minutes à lire."""
    from concurrent.futures import ThreadPoolExecutor

    chemins = sorted(Path(dossier).glob(f"{taille}/*.pt"))
    with ThreadPoolExecutor(32) as ex:
        lus = list(ex.map(lambda c: torch.load(c, map_location="cpu", weights_only=False), chemins))
    torch.save({c.stem: d for c, d in zip(chemins, lus)}, Path(dossier) / f"{taille}.pt")
    return len(lus)


class Banque:
    """Décors gardés, chargés en mémoire vive et envoyés sur le GPU à la demande."""

    def __init__(self, dossier, dev, taille, controle=False):
        lus = torch.load(Path(dossier) / f"{taille}.pt", map_location="cpu", weights_only=False)
        self.decors, self.dev = [d for n, d in sorted(lus.items()) if a_part(n) == controle], dev
        assert self.decors, f"aucun décor dans {dossier}/{taille}.pt"

    def tirer(self, alea):
        return deballer(alea.choice(self.decors), self.dev)


def choisir(n, graine=0):
    """`n` modèles au hasard parmi les catégories LVIS d'Objaverse, avec leur chemin dans le dépôt."""
    from huggingface_hub import hf_hub_download

    lire = lambda f: json.load(gzip.open(hf_hub_download(DEPOT, f, repo_type="dataset"), "rt"))
    lvis, chemins = lire("lvis-annotations.json.gz"), lire("object-paths.json.gz")
    alea = random.Random(graine)
    categories = sorted(lvis)
    pris = {}
    while len(pris) < n:  # une catégorie puis un modèle : les catégories fréquentes ne dominent pas
        u = alea.choice(sorted(lvis[alea.choice(categories)]))
        if u not in EXCLUS and u in chemins:
            pris[u] = chemins[u]
    return sorted(pris.items())


def fabriquer(uid, chemin_glb, sortie, tailles=((176, None, 2),)):
    """Écrit les décors d'un modèle. `tailles` : (côté de grille, pixels par cellule ou None, nombre de points de vue)."""
    faits = 0
    for R, q, n in tailles:
        alea = random.Random(f"{uid} {R} {q}")
        for k in range(n):
            v, f, nn, piece = lire_glb(chemin_glb, alea)
            if not 200 <= len(f) <= 1_500_000 or not np.isfinite(v).all():
                return faits
            forme = FormeMaille(v, f, nn, piece, alea)
            decor = creer_decor(alea.randrange(2**31), "cpu", R, forme_fixe=forme, essais_max=4, q_fixe=q)
            if decor is None or not decor.lum[:, 0].any():
                continue
            d = Path(sortie) / nom_taille(R, q)
            d.mkdir(parents=True, exist_ok=True)
            torch.save(emballer(decor), d / f"{uid}_{k}.pt")
            faits += 1
    return faits


def lire_tailles(texte):
    """« 176:2,176q4:1 » donne (côté, pixels par cellule ou None, points de vue) pour chaque taille."""
    t = []
    for x in texte.split(","):
        cote, k = x.split(":")
        R, _, q = cote.partition("q")
        t.append((int(R), int(q) if q else None, int(k)))
    return t


def telecharger(n, graine, dossier, limite=25e6):
    """Copie `n` modèles au plus sur le disque. À lancer là où Internet répond (nœud de connexion du cluster)."""
    from concurrent.futures import ThreadPoolExecutor

    from huggingface_hub import get_hf_file_metadata, hf_hub_download, hf_hub_url

    def un(m):
        uid, chemin = m
        try:
            if (get_hf_file_metadata(hf_hub_url(DEPOT, chemin, repo_type="dataset")).size or 0) > limite:
                return False
            hf_hub_download(DEPOT, chemin, repo_type="dataset", local_dir=dossier)
            return True
        except Exception as e:  # un modèle qui manque ne doit pas arrêter les autres
            print(uid, type(e).__name__, flush=True)
            return False

    with ThreadPoolExecutor(8) as ex:
        return sum(ex.map(un, choisir(n, graine)))


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="action", required=True)
    a = s.add_parser("telecharger", help="copie les modèles, là où Internet répond")
    a.add_argument("glb", type=Path)
    a.add_argument("--n", type=int, default=2000)
    a.add_argument("--graine", type=int, default=2)
    a = s.add_parser("fabriquer", help="calcule les décors sur processeur")
    a.add_argument("glb", type=Path)
    a.add_argument("sortie", type=Path)
    a.add_argument("--tailles", default="176:2,176q4:1,320:1")
    a.add_argument("--part", default="0/1", help="i/n : une tâche sur n")
    a = s.add_parser("reunir", help="un fichier par taille")
    a.add_argument("sortie", type=Path)
    a = p.parse_args()
    if a.action == "telecharger":
        print(telecharger(a.n, a.graine, a.glb), "modèles copiés dans", a.glb)
    elif a.action == "fabriquer":
        i, n = map(int, a.part.split("/"))
        faits = 0
        for f in sorted(a.glb.rglob("*.glb"))[i::n]:
            try:
                faits += fabriquer(f.stem, f, a.sortie, lire_tailles(a.tailles))
            except Exception as e:
                print(f.stem, type(e).__name__, e, flush=True)
        print(faits, "décors")
    else:
        for d in sorted(x for x in a.sortie.iterdir() if x.is_dir()):
            print(d.name, reunir(a.sortie, d.name))
