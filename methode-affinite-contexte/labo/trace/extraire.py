"""Des rendus de `rendre.py` aux rasters d'entraînement, par la même extraction que les vraies photos.

python -m labo.trace.extraire <dossier> <sortie> [--part i/n] [--refs 4] [--attendre] [--effacer]
Écrit `<sortie>/<n>_<ref>.pt` : raster compact à pleine grille, étiquette, point, normale de chaque cellule, dans l'ordre du masque.
"""

import argparse
import json
import math
import random
import time
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.descripteurs import depuis_cache
from affinite_contexte.extraction import extraire
from affinite_contexte.lecture import Rayons, Scene
from affinite_contexte.modele import CELLULES_MIN, rasteriser


class SceneTracee(Scene):
    """Une scène rendue, avec un bruit de capteur, des erreurs de calibration et de recalage tirés au hasard."""

    def masque(self, k):
        return self.masques[k]

    def pile(self, k, cadre):
        a, b = self.coins[k]
        y0, y1, x0, x1 = cadre[0] - a, cadre[1] - a, cadre[2] - b, cadre[3] - b
        assert min(y0, x0) >= 0 and y1 <= self.images[k].shape[1] and x1 <= self.images[k].shape[2], "cadre hors de la fenêtre rendue"
        return self.images[k][:, y0:y1, x0:x1].astype(np.float32), self.maxima[k][:, y0:y1, x0:x1].astype(np.float32)


def lire_pose(chemin, L):
    import OpenEXR

    c = {}
    for p in OpenEXR.File(str(chemin)).parts:
        c.update(p.channels)
    images = np.stack([c[f"ViewLayer.Combined_led{j:02d}"].pixels[..., :3] for j in range(L)])
    return images, c["ViewLayer.objet.X"].pixels > 0.5


def bruit_lisse(v, h, echelle):
    """Déplacement lisse de moyenne nulle et d'écart-type 1, somme de quelques ondes dans l'espace."""
    k = h.normal(size=(12, 3)) * 2 * math.pi / echelle / 1.7
    return np.cos(v @ k.T + h.uniform(0, 2 * math.pi, 12)).sum(1) / math.sqrt(6)


def flouter(im, sigma):
    """Flou gaussien de [L, H, W, 3] sur l'image."""
    r = 3
    x = torch.arange(-r, r + 1, device=im.device, dtype=im.dtype)
    g = torch.exp(-0.5 * (x / sigma) ** 2)
    g = g / g.sum()
    c = im.permute(0, 3, 1, 2).flatten(0, 1)[:, None]
    c = torch.nn.functional.conv2d(c, g.view(1, 1, 1, -1), padding=(0, r))
    c = torch.nn.functional.conv2d(c, g.view(1, 1, -1, 1), padding=(r, 0))
    return c[:, 0].unflatten(0, (len(im), 3)).permute(0, 2, 3, 1)


def charger(dossier, dev="cpu", ideal=False, prefixe="pose"):
    """`ideal` : ni bruit, ni gain, ni flou, ni erreur de recalage. Sert à comparer deux moteurs de rendu (E076)."""
    d = json.loads((dossier / "scene.json").read_text())
    with np.load(dossier / "geo.npz") as z:
        v, f, e = z["v"], z["f"], z["e"]
        vrai = reflectance_faces(z, d["mats"])
    alea, h = random.Random(d["graine"] + 1), np.random.default_rng(d["graine"] + 1)
    L, V, n = len(d["I0"]), len(d["C"]), d["cote"]
    propre = d["propre"] or ideal
    a, b = 10 ** alea.uniform(-9.5, -8), 10 ** alea.uniform(-5.6, -4.3)
    gain = np.exp((0.0 if propre else alea.choice([0.0, 0.02, 0.06])) * h.normal(size=L)).astype(np.float32)
    if not propre and (alea_g := random.Random(f"gains {d['graine']}")).random() < 0.5:  # comme sur les vrais objets : un écart lisse le long du dôme
        u = np.array(d["led_pos"])
        u = u[:, :2] / np.linalg.norm(u, axis=1).max()
        phi = alea_g.uniform(0, 2 * math.pi)
        c = u @ [math.cos(phi), math.sin(phi)]
        gain *= np.exp(-alea_g.uniform(0.02, 0.16) * (c - c.min()) / max(np.ptp(c), 1e-6)).astype(np.float32)
    echelle = np.asarray(echelle_rvb(), np.float32) * np.exp(0.05 * h.normal(size=3) + 0.08 * (alea.random() - 0.5)).astype(np.float32)
    if ideal:
        a, b, gain, echelle = 0.0, 0.0, np.ones(L, np.float32), np.asarray(echelle_rvb(), np.float32)
    images, maxima, masques, p99, coins = [], [], [], [], []
    (W, H), cadres = d.get("taille_image", [n, n]), d.get("cadres")
    g, t = torch.Generator(dev).manual_seed(d["graine"]), lambda x: torch.as_tensor(x, device=dev)
    flou = alea.uniform(0.3, 0.7) if not propre and alea.random() < 0.4 else 0.0
    for k in range(V):
        im, m = lire_pose(dossier / f"{prefixe}_{k}.exr", L)
        im = t(im).float().clamp_min(0) * t(gain)[:, None, None, None] * t(echelle)
        if flou:
            im = flouter(im, flou)
        im = (im + (a + b * im).sqrt() * torch.randn(im.shape, generator=g, device=dev)).clamp(max=1.0)
        images.append(im.half().cpu().numpy()), maxima.append(im.amax(-1).half().cpu().numpy())
        p99.append(im[:, t(m)][:, ::7].flatten(1).quantile(0.99, 1).cpu().numpy() if m.sum() > 100 else np.zeros(L))
        if cadres:  # la fenêtre rendue, replacée dans l'image entière
            x0, y0, x1, y1 = cadres[k]
            assert m.shape == (y1 - y0, x1 - x0), (m.shape, cadres[k])
            coins.append((y0, x0))
            grand = np.zeros((H, W), bool)
            grand[y0:y1, x0:x1] = m
            m = grand
        else:
            coins.append((0, 0))
        masques.append(m)
    # Images noires écartées comme dans MARTINE : 99e centile sous 2 % de la médiane des LED de la pose
    p99 = np.stack(p99)
    exclues = p99 < 0.02 * np.median(p99, 1, keepdims=True)
    R, C = np.array(d["R"]), np.array(d["C"])
    if not propre and alea.random() < 0.6:  # recalage : quelques dixièmes de pixel, propres à chaque vue
        s = alea.uniform(0.05, 0.4) / d["focale"]
        for k in range(V):
            w = h.normal(size=3) * s
            K = np.array([[0, -w[2], w[1]], [w[2], 0, -w[0]], [-w[1], w[0], 0]])
            R[k] = R[k] @ np.linalg.qr(np.eye(3) + K)[0] @ np.diag(np.sign(np.diag(np.linalg.qr(np.eye(3) + K)[1])))
    if not propre and alea.random() < 0.35:  # maillage scanné : petites erreurs lisses le long de la surface
        import trimesh

        nv = np.asarray(trimesh.Trimesh(v, f, process=False).vertex_normals)
        v = (v + nv * (alea.uniform(0.01, 0.06) * bruit_lisse(v, h, alea.uniform(4, 15)))[:, None]).astype(np.float32)
    leds = {"pos": np.array(d["led_pos"]), "axe": np.array(d["led_axe"]), "mu": np.array(d["mu"]), "I0": np.array(d["I0"])}
    s = SceneTracee(nom=dossier.name, R=R, C=C, f=d["focale"], cx=d.get("centre_image", [n / 2 - 0.5])[0],
                    cy=d.get("centre_image", [n / 2 - 0.5])[-1], largeur=W, hauteur=H, leds=leds,
                    exclues=exclues, rayons=Rayons(v, f, fils=2), poses=list(range(V)), centre=v.mean(0, dtype=np.float64),
                    haut=np.array([0.0, 0, 1]), sol=float(v[:, 2].min()))
    s.coins = coins
    s.images, s.maxima, s.masques, s.etiquettes, s.desc, s.vrai = images, maxima, masques, e, d, vrai
    return s


def reflectance_faces(geo, mats):
    """Réflectance vraie de chaque face, dans l'unité du simulateur [F, 13]. Rien si la scène date d'avant `fin`."""
    if "pente" not in mats[0] or "uv" in geo:
        return None
    from affinite_contexte.simulateur import reflectance

    e = torch.as_tensor(geo["e"].astype(np.int64))
    par = lambda c: torch.tensor([m[c] for m in mats], dtype=torch.float32)[e]
    coins = lambda c: torch.as_tensor(geo[c].astype(np.float32)).view(len(e), 3, -1).mean(1)
    return reflectance(coins("r1")[:, 0] ** 2, coins("r2")[:, 0] ** 2, par("w2"), par("vernis"), coins("f0"), par("fin"), par("pente"), par("sheen"))


def compacter(r):
    m, mp = r.masque > 0, r.masque_px > 0
    return {"x": r.x[:, m].half().cpu(), "relief": r.relief[:, mp].half().cpu(), "q": r.q, "masque": m.cpu(), "masque_px": mp.cpu()}


@torch.no_grad()
def exemple(scene, ref, vues=8, dev="cpu"):
    c = extraire(scene, ref, vues)
    lot = depuis_cache(c, None, dev)
    if len(lot.grille) < 1500:
        return None
    r = rasteriser(lot)
    face = torch.as_tensor(c["face"], dtype=torch.long)
    e = torch.as_tensor(scene.etiquettes.astype(np.int64))[face.clamp_min(0)]
    e = torch.where(face < 0, -1, e)
    carte = torch.full(r.masque.shape, -1, dtype=torch.long)
    g = lot.grille.cpu()
    carte[g // lot.W, g % lot.W] = torch.arange(len(g))
    o = carte[r.masque.cpu() > 0]
    rep = lot.rep
    vrai = {} if scene.vrai is None else {"refait": 2, "vrai": torch.where(face[:, None] < 0, torch.nan, scene.vrai[face.clamp_min(0)])[o].half()}
    return {**compacter(r), **vrai, "e": e[o].to(torch.int8), "P": lot.P[rep].cpu()[o].half(), "N": lot.Ng[rep].cpu()[o].half(), "ref": ref,
            "vues": vues, "source": scene.desc["source"], "K": len(scene.desc["mats"]), "axes": lot.axes.cpu(),
            "origine": scene.desc.get("origine", False), "fines": scene.desc.get("fines", False)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossier", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--part", default="0/1")
    p.add_argument("--refs", type=int, default=4)
    p.add_argument("--attendre", action="store_true")
    p.add_argument("--effacer", action="store_true")
    p.add_argument("--dev", default="cpu")
    a = p.parse_args()
    torch.set_num_threads(1 if a.dev == "cpu" and a.part != "0/1" else 8)
    i, n = map(int, a.part.split("/"))
    a.sortie.mkdir(parents=True, exist_ok=True)
    while True:
        faire = [x for x in sorted(a.dossier.glob("[0-9]*")) if (int(x.name) // 8) % n == i and (x / "rendu").exists() and not (x / "extrait").exists()]
        for x in faire:
            t = time.time()
            try:
                s = charger(x, a.dev)
                alea = random.Random(int(x.name))
                refs = [0] + sorted(alea.sample(range(1, len(s.C)), a.refs - 1))
                for j, ref in enumerate(refs):
                    vues = 8 if j < a.refs - 1 or alea.random() < 0.5 else alea.choice([1, 2, 4])
                    d = exemple(s, ref, vues, a.dev)
                    if d is not None:
                        torch.save(d, a.sortie / f"{x.name}_{ref}.tmp")
                        (a.sortie / f"{x.name}_{ref}.tmp").rename(a.sortie / f"{x.name}_{ref}.pt")
                (x / "extrait").touch()
                print(f"EXTRAIT {x.name} {time.time() - t:.1f} s", flush=True)
            except torch.OutOfMemoryError:  # GPU partagé : la scène sera reprise plus tard
                torch.cuda.empty_cache()
                time.sleep(15)
                continue
            except Exception as err:
                (x / "extrait").touch()
                print(f"ECHEC {x.name} {type(err).__name__} {err}", flush=True)
            if a.dev != "cpu":
                torch.cuda.empty_cache()
            if a.effacer:
                for f in [*x.glob("pose_*.exr"), x / "geo.npz"]:
                    f.unlink(missing_ok=True)
        if not a.attendre or (a.dossier / "fini").exists() and not faire:
            break
        if not faire:
            time.sleep(3)
