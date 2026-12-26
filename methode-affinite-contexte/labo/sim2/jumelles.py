"""Quarante scènes jumelles : la même scène, au même format, pour Blender (`labo/trace/rendre.py`), l'ancien simulateur (`ancien.py`) et le nouveau (`traceur.py`).

python -m labo.sim2.jumelles <dossier> --glb <modèles> --gso <chaussures> [--part i/n]
Choisies pour mettre l'ancien simulateur en difficulté : creux, métaux qui se reflètent, petites pièces, tissus, blancs proches, chaussures. Les matières suivent l'ancienne loi, la
seule que l'ancien simulateur connaisse. 25 scènes servent au réglage, 15 au contrôle, tirées avant toute mesure (`CONTROLE`).
"""

import argparse
import json
import math
import random
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

from affinite_contexte.descripteurs import normer
from affinite_contexte.geometrie_sim import Forme
from affinite_contexte.maillages import FormeGardee, lire_glb
from affinite_contexte.simulateur import _dispositif, _regard, tirer_matieres
from labo.trace.fabriquer import cameras, decouper, distance_aretes, mailler, tuile_relief, zone_fine

FAMILLES = ["creux"] * 8 + ["metaux"] * 8 + ["petites"] * 6 + ["tissus"] * 6 + ["blancs"] * 6 + ["chaussures"] * 6
PART_CONTROLE = {"creux": 3, "metaux": 3, "petites": 2, "tissus": 2, "blancs": 2, "chaussures": 3}


def _controle():
    alea, s = random.Random("controle e076"), []
    for f, k in PART_CONTROLE.items():
        s += alea.sample([i for i, x in enumerate(FAMILLES) if x == f], k)
    return tuple(sorted(s))


CONTROLE = _controle()
REGLAGE = tuple(i for i in range(len(FAMILLES)) if i not in CONTROLE)
CATEGORIES = {
    "creux": ("bowl", "mug", "basket", "bucket", "pitcher_(vessel_for_liquid)", "saucepan", "teacup", "flowerpot", "ashtray", "vase", "pot"),
    "metaux": ("teakettle", "faucet", "wrench", "padlock", "trophy_cup", "candlestick", "bell", "kettle", "kitchen_sink", "corkscrew", "lantern", "chalice", "anklet", "doorknob"),
    "petites": ("clock", "camera", "lamp", "binoculars", "typewriter", "stapler_(stapling_machine)", "headset", "alarm_clock", "tape_measure", "sewing_machine"),
    "tissus": ("backpack", "teddy_bear", "hat", "cushion", "handbag", "glove", "doll", "beanbag", "pouch", "suitcase"),
    "blancs": ("figurine", "teapot", "vase", "pitcher_(vessel_for_liquid)", "saltshaker", "toy", "mug", "soap", "sculpture", "chess_piece"),
}


def _luit(m, seuil):
    return m["alpha"] < seuil or m["vernis"] > 0


ATTENDU = {
    "creux": lambda ms: 1 <= len(ms) <= 4 and any(_luit(m, 0.12) for m in ms),
    "metaux": lambda ms: 2 <= len(ms) <= 4 and all(m["metal"] for m in ms) and any(m["alpha"] < 0.08 for m in ms),
    "petites": lambda ms: 2 <= len(ms) <= 5,
    "tissus": lambda ms: 4 <= len(ms) <= 9 and sum(m["relief"] is not None for m in ms) >= 0.7 * len(ms),
    "blancs": lambda ms: 3 <= len(ms) <= 6 and not any(m["metal"] for m in ms),
    "chaussures": lambda ms: 4 <= len(ms) <= 9 and sum(m["relief"] is not None for m in ms) >= 0.6 * len(ms),
}


def lire_gso(dossier, alea):
    """Une chaussure de Google Scanned Objects et des pièces grossières : groupes de couleur, de hauteur et d'orientation, lissés sur les faces voisines."""
    import trimesh
    from PIL import Image
    from scipy.cluster.vq import kmeans2
    from scipy.sparse import coo_matrix

    objs = sorted(Path(dossier).rglob("*.obj"))
    c = alea.choice(objs)
    m = trimesh.load(c, process=False, force="mesh")
    v, f = np.asarray(m.vertices, float), np.asarray(m.faces)
    im = next(iter(sorted(c.parent.rglob("*texture*.png")) + sorted(c.parent.rglob("*.png"))))
    t = np.asarray(Image.open(im).convert("RGB").resize((1024, 1024)), float) / 255
    uv = np.asarray(m.visual.uv)[f].mean(1)
    coul = t[((1 - uv[:, 1]) * 1023).clip(0, 1023).astype(int), (uv[:, 0] * 1023).clip(0, 1023).astype(int)]
    n = np.asarray(m.face_normals)
    p = v[f].mean(1)
    p = (p - p.min(0)) / np.ptp(p, axis=0).max()
    x = np.hstack([1.2 * coul, 2.0 * p[:, 2:], 0.7 * p[:, 1:2], 0.25 * n])
    ij = m.face_adjacency
    A = coo_matrix((np.ones(2 * len(ij)), (np.r_[ij[:, 0], ij[:, 1]], np.r_[ij[:, 1], ij[:, 0]])), shape=(len(f),) * 2).tocsr()
    k = alea.randint(6, 9)
    e = kmeans2(x, k, seed=alea.randrange(2**31), minit="++")[1]
    for _ in range(12):
        votes = np.stack([A @ (e == j) + 1.01 * (e == j) for j in range(k)], 1)
        e = votes.argmax(1)
    return v, f, np.asarray(m.vertex_normals), np.unique(e, return_inverse=True)[1], c.parent.name if c.stem == "model" else c.stem


def forme_de(famille, i, alea, g, glb, gso):
    """Sommets en mm, faces, normales ou rien, pièce par face, forme pour l'ancienne loi, source."""
    if famille == "creux" and i % 2 == 0:
        while True:
            forme = Forme(alea, g, "cpu")
            if forme.genre == "revolution" and forme.pieces[0][3][2] > 0 and forme.taille > 40:
                break
        v, f, _ = mailler(forme)
        return v, f, None, forme.piece(torch.as_tensor(v[f].mean(1), dtype=torch.float32)).numpy(), forme, "revolution"
    for _ in range(30):
        if famille == "chaussures":
            v, f, nn, piece, nom = lire_gso(gso, alea)
        else:
            cats = {}
            for u, m in glb["fiches"].items():
                if m["categorie"] in CATEGORIES[famille]:
                    cats.setdefault(m["categorie"], []).append(u)
            nom = alea.choice(cats[alea.choice(sorted(cats))])
            try:
                v, f, nn, piece = lire_glb(glb["dossier"] / glb["fiches"][nom]["chemin"], alea, famille == "petites")
            except Exception as e:
                print("  écarté", nom, type(e).__name__, flush=True)
                continue
        if not 1000 <= len(f) <= 250_000 or not np.isfinite(v).all():
            continue
        taille = alea.uniform(60, 110)
        c = (v.min(0) + v.max(0)) / 2
        v = (v - c) * (1.25 * taille / np.linalg.norm(v - c, axis=1).max())
        v, f, nn, piece = decouper(v, f, nn, piece, max(0.9, taille / 60))
        if len(f) <= 700_000:
            return v, f, nn, piece, FormeGardee(taille, int(piece.max() + 1)), nom
    raise RuntimeError("aucune forme")


def grain_tuile(pente, g, cote=16.0, n=512):
    """Grain de fonderie ou de sablage : bruit gaussien périodique de 0,4 mm, à la pente voulue."""
    k = torch.fft.fftfreq(n, cote / n)
    q = (k[:, None] ** 2 + k[None] ** 2).sqrt()
    h = torch.fft.ifft2(torch.fft.fft2(torch.randn(n, n, generator=g)) * torch.exp(-((q * 0.4 - 1) / 0.5) ** 2)).real
    p = cote / n
    d = (((torch.roll(h, -1, 0) - torch.roll(h, 1, 0)) / (2 * p)) ** 2 + ((torch.roll(h, -1, 1) - torch.roll(h, 1, 1)) / (2 * p)) ** 2).mean().sqrt()
    return (h * pente / d).numpy().astype(np.float32)


def uv_axe(tri, centre, n):
    """Projection de l'ancien simulateur : les deux axes de l'objet autres que celui de la normale."""
    axe = np.abs(n).argmax(1)
    autres = np.array([[1, 2], [0, 2], [0, 1]])[axe]
    return np.take_along_axis(tri, np.repeat(autres[:, None], 3, 1), 2)


def scene(n, glb, gso):
    famille = FAMILLES[n]
    alea, g = random.Random(f"jumelle {n}"), torch.Generator().manual_seed(76_000 + n)
    v, f, nn, piece, forme, source = forme_de(famille, n, alea, g, glb, gso)
    dist = alea.uniform(480, 950) + forme.taille
    C = cameras(alea, dist)
    cote = alea.randint(300, 400)
    centre_v = v.mean(0)
    rayon = float(np.linalg.norm(v - centre_v, axis=1).max())
    focale = cote / 2 / math.tan(math.asin(min(0.9, 1.03 * rayon / float(C.norm(dim=1).min()))))
    pos, axe, mu, I0 = _dispositif(alea, g, "cpu", dist, 30)
    support = {"z": float(v[:, 2].min()) - alea.uniform(0, 3), "rayon": alea.choice([350.0, forme.taille * alea.uniform(1.2, 6)]),
               "albedo": math.exp(alea.uniform(math.log(0.015), math.log(0.6)))} if alea.random() < 0.6 else None
    pas = dist / focale
    tri = torch.as_tensor(v[f], dtype=torch.float32)
    centre, piece_t = tri.mean(1), torch.as_tensor(piece, dtype=torch.long)
    decor = SimpleNamespace(forme=forme, lot=SimpleNamespace(P=centre[torch.randperm(len(centre), generator=g)[:20000]], pas=pas))
    for essai in range(20_000):
        graine = 76_000_000 + 100_000 * n + essai
        h = tirer_matieres(decor, random.Random(graine), torch.Generator().manual_seed(graine), graine, par_piece=famille in ("chaussures", "petites") and len(forme.pieces) > 1)
        if not ATTENDU[famille](h.mats):
            continue
        if famille in ("petites",):
            alea_z, g_z = random.Random(f"fines {n}"), torch.Generator().manual_seed(n)
            aretes = distance_aretes(v, f)
            for _ in range(2):
                h.peints.append((zone_fine(alea_z, g_z, decor.lot.P, forme.taille, pas, aretes), alea_z.randrange(len(h.mats))))
        e, _, rho_c, f0_c = h.matiere(centre, piece_t)
        part = torch.bincount(e, minlength=len(h.mats)).float() / len(e)
        if (part > 0.02).sum() >= min(len(h.mats), 2 if famille != "creux" else 1):
            break
    else:
        raise RuntimeError(f"{n} : aucune matière")
    blanchir = (lambda r: (0.7 * torch.exp(0.1 * torch.log(r.clamp_min(0.01) / 0.3))).clamp(0.5, 0.88)) if famille == "blancs" else lambda r: r
    coins = (0.75 * tri + 0.25 * centre[:, None]).reshape(-1, 3)
    ec, mc, rho, f0 = h.matiere(coins, piece_t.repeat_interleave(3))
    _, m0, _, _ = h.matiere(centre, piece_t)
    ailleurs, tri3 = ec != e.repeat_interleave(3), lambda x: x.repeat_interleave(3, 0)
    rho = blanchir(torch.where(ailleurs[:, None], tri3(rho_c), rho))
    f0 = torch.where(ailleurs[:, None], tri3(f0_c), f0)
    a1, a2 = (torch.where(ailleurs, tri3(m0[k]), mc[k]) for k in ("alpha", "alpha2"))
    presents = torch.unique(e)
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    fn /= np.linalg.norm(fn, axis=1, keepdims=True).clip(1e-20)
    if nn is None:
        s = np.zeros_like(v)
        for j in range(3):
            np.add.at(s, f[:, j], np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]))
        nn = s / np.linalg.norm(s, axis=1, keepdims=True).clip(1e-20)
    mats, geo = [], {}
    for r, k in enumerate(presents.tolist()):
        m = h.mats[k]
        d = {c: float(m[c]) for c in ("metal", "w2", "sigma", "sheen", "vernis", "aniso", "enveloppe", "fond")} | {"creux": float(m["relief"][3]) if m["relief"] else 0.0}
        d["substance"], d["f0_ref"], d["alpha_ref"] = ("metal" if m["metal"] else "dielectrique"), list(map(float, m["f0"])), float(m["alpha"])
        if m["enveloppe"] > 0:
            d["sss_mm"] = math.exp(alea.uniform(math.log(0.3), math.log(3)))
        if h.reliefs[k] is not None:
            # `tuile_relief` range u en lignes. Ici la ligne est v : on transpose
            geo[f"tA{r}_h"], d["coteA"] = tuile_relief(h.reliefs[k], k, g)
            geo[f"tA{r}_h"] = np.ascontiguousarray(geo[f"tA{r}_h"].T)
            motif = h.reliefs[k]  # l'ancien simulateur lira exactement ce motif : sans rotation, et aux fréquences de la tuile
            motif.R, pas_k = torch.eye(2), 2 * math.pi / d["coteA"]
            if motif.genre in ("bosses", "cuir", "stries"):
                motif.k = (motif.k / pas_k).round() * pas_k
            d["creux_bornes"] = [float(x) for x in np.quantile(geo[f"tA{r}_h"], [0.02, 0.98])]
        if m["grain"]:
            geo[f"tB{r}_h"], d["coteB"] = grain_tuile(m["grain"], g), 16.0
        mats.append(d)
    rang = torch.full((int(e.max()) + 1,), -1)
    rang[presents] = torch.arange(len(presents))
    tangente = np.cross(np.asarray(nn)[f].reshape(-1, 3), h.direction.numpy())
    geo |= {"v": v.astype(np.float32), "f": f.astype(np.int32), "n": np.asarray(nn, np.float32), "e": rang[e].numpy().astype(np.uint8),
            "rho": rho.numpy().astype(np.float16), "f0": f0.numpy().astype(np.float16), "r1": a1.sqrt().numpy().astype(np.float16), "r2": a2.sqrt().numpy().astype(np.float16),
            "m": np.ones(3 * len(f), np.float16), "uv": uv_axe(v[f], None, fn).reshape(-1, 2).astype(np.float32),
            "tan": (tangente / np.linalg.norm(tangente, axis=1, keepdims=True).clip(1e-9)).astype(np.float16)}
    liste = lambda x: np.asarray(x, float).tolist()
    desc = {"format": 2, "n": n, "famille": famille, "source": source, "taille": forme.taille, "cote": cote, "focale": focale, "cible": liste(centre_v),
            "R": liste(np.stack([_regard(c).numpy() for c in C])), "C": liste(C.numpy() + centre_v), "led_pos": liste(pos), "led_axe": liste(axe), "mu": liste(mu), "I0": liste(I0),
            "support": support, "mats": mats, "propre": True, "graine": graine % 2**31}
    garde = {"mats": [h.mats[k] for k in presents.tolist()], "reliefs": [h.reliefs[k] for k in presents.tolist()], "direction": h.direction}
    return desc, geo, garde


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("--glb", type=Path, required=True)
    p.add_argument("--gso", type=Path, required=True)
    p.add_argument("--part", default="0/1")
    a = p.parse_args()
    torch.set_num_threads(1)
    i, parts = map(int, a.part.split("/"))
    glb = {"dossier": a.glb, "fiches": json.loads((a.glb / "modeles.json").read_text())}
    for n in range(i, len(FAMILLES), parts):
        d = a.sortie / f"{n:05d}"
        if (d / "scene.json").exists():
            continue
        desc, geo, garde = scene(n, glb, a.gso)
        d.mkdir(parents=True, exist_ok=True)
        np.savez(d / "geo.npz", **geo)
        torch.save(garde, d / "ancien.pt")
        (d / "scene.json").write_text(json.dumps(desc))
        print(n, desc["famille"], desc["source"][:24], "faces", len(geo["f"]), "K", len(desc["mats"]), "contrôle" if n in CONTROLE else "", flush=True)
