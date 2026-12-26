"""Compare une pose entière tracée à son rendu de Blender : python -m labo.sim2.essai_image <scène> [spp] [pose]"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch

from labo.sim2 import traceur as T
from labo.sim2.voir import ranger, tons
from labo.trace.extraire import lire_pose

d = Path(sys.argv[1])
spp, k = int(sys.argv[2]) if len(sys.argv) > 2 else 32, int(sys.argv[3]) if len(sys.argv) > 3 else 0
prefixe = sys.argv[4] if len(sys.argv) > 4 else "bis"
desc = json.loads((d / "scene.json").read_text())
geo = dict(np.load(d / "geo.npz"))
t = time.time()
sc = T.Scene(desc, geo)
R, C = np.array(desc["R"]), np.array(desc["C"])
P = np.einsum("vij,lj->vli", R, np.array(desc["led_pos"])) + C[:, None]
A = np.einsum("vij,lj->vli", R, np.array(desc["led_axe"]))
im, m = lire_pose(d / f"{prefixe}_{k}.exr", len(desc["I0"]))
n = desc["cote"]
q = (geo["v"] - C[k]) @ R[k]
u = desc["focale"] * q[:, :2] / q[:, 2:] / n + 0.5
x0 = y0 = 0  # sans `taille_image`, Blender écrit le cadre entier
print("fenêtre", x0, y0, "image", im.shape)
h, w = m.shape
yy, xx = np.mgrid[0:h, 0:w]
pix = np.stack([xx.ravel() + x0, yy.ravel() + y0], 1).astype(np.float32)
for passe in range(3):
    torch.cuda.synchronize()
    t1 = time.time()
    y, vu = T.tracer(sc, R, C, desc["focale"], (n / 2 - 0.5, n / 2 - 0.5), P, A, desc["mu"], desc["I0"], pix, torch.full((len(pix),), k), spp=spp, graine=passe, ecretage=30.0)
    y.sum().item()
    print(f"passe {passe} : {time.time() - t1:.2f} s pour {len(pix)} pixels, {spp} échantillons", flush=True)
print(f"scène {t1 - t:.2f} s")
y = y.permute(1, 0, 2).reshape(len(desc["I0"]), h, w, 3).cpu().numpy()
vu = vu.cpu().numpy().reshape(h, w)
print("masque", (vu > 0.5).sum(), m.sum(), ((vu > 0.5) != m).sum())
im = im.astype(np.float32)
for nom, z in (("objet", m), ("support", ~m)):
    a, b = im[:, z], y[:, z]
    print(nom, "énergie nôtre / Blender par canal", (b.sum((0, 1)) / a.sum((0, 1)).clip(1e-9)).round(4), "écart relatif L1", round(float(np.abs(a - b).sum() / a.sum().clip(1e-9)), 4))
L = [1, len(im) // 3 + 1, 2 * len(im) // 3 + 1]
v = []
for j in [None, *L]:
    a, b = (im.mean(0), y.mean(0)) if j is None else (im[j], y[j])
    blanc = max(1e-6, float(np.quantile(a.max(-1), 0.985)))
    v += [tons(a, blanc), tons(b, blanc), (np.clip(0.5 + 2 * (b - a) / blanc, 0, 1) * 255).astype(np.uint8)]
ranger(v, 6, 300).save(d / "essai.png")
a, b = im[:, m].sum((0, 2)), y[:, m].sum((0, 2))
r = b / a.clip(1e-6)
print("rapport par pixel, quantiles 5 25 50 75 95 :", np.quantile(r, [0.05, 0.25, 0.5, 0.75, 0.95]).round(4), "| part de l'écart d'énergie dans les 5 % de pixels les plus clairs",
      round(float((a - b)[a > np.quantile(a, 0.95)].sum() / (a - b).sum()), 2))
