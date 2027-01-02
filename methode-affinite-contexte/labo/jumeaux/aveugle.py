"""Épreuve à l'aveugle (E259) : des couples photo / copie au même endroit, dans un ordre tiré au hasard.

    python -m labo.jumeaux.aveugle <dossier> <graine> <copies>/<version>:<jeu>:<objet>:<tier>:<pose>[,pose] ...

Écrit `NN.png` (gauche et droite : deux lampes chacune, même exposition) et `cle.json`, à ne pas montrer au juge."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from affinite_contexte.lecture import charger_scene

COTE, GROS = 180, 3


def principal():
    sortie, h, cle, n = Path(sys.argv[1]), np.random.default_rng(int(sys.argv[2])), {}, 0
    sortie.mkdir(parents=True, exist_ok=True)
    for x in sys.argv[3:]:
        d, jeu, objet, tier, poses = x.split(":")
        s = charger_scene(jeu, objet, tier)
        for k in map(int, poses.split(",")):
            with np.load(Path(d) / objet / f"pose_{k:02d}.npz") as z:
                c, J = tuple(int(q) for q in z["cadre"]), z["I"].astype(np.float32)
            I = s.pile(k, c)[0]
            m = s.masque(k)[c[0]:c[1], c[2]:c[3]]
            H, W = m.shape
            a = min(COTE, H, W)
            for _ in range(200):
                y, xx = int(h.integers(0, H - a + 1)), int(h.integers(0, W - a + 1))
                if m[y:y + a, xx:xx + a].mean() > 0.9 or _ > 150 and m[y:y + a, xx:xx + a].mean() > 0.6:
                    break
            f = (slice(y, y + a), slice(xx, xx + a))
            clair = np.array([I[j][f].mean() for j in range(len(I))])
            L = np.argsort(-clair)[h.choice(len(I) // 2, 2, replace=False)]
            p, q = [], []
            for j in L:
                e = 0.85 / max(np.quantile(I[j][f][m[f]], 0.985), 1e-6)
                for liste, im in ((p, I), (q, J)):
                    u = np.clip(im[j][f] * m[f][..., None] * e, 0, 1) ** (1 / 2.2)
                    liste.append(np.asarray(Image.fromarray((u * 255).astype(np.uint8)).resize((a * GROS, a * GROS), Image.BICUBIC)))
            photo_a_gauche = bool(h.random() < 0.5)
            g, r = (np.concatenate(t, 0) for t in ((p, q) if photo_a_gauche else (q, p)))
            Image.fromarray(np.concatenate([g, np.full((len(g), 24, 3), 255, np.uint8), r], 1)).save(sortie / f"{n:02d}.png")
            cle[f"{n:02d}"] = {"photo": "gauche" if photo_a_gauche else "droite", "version": Path(d).name, "objet": objet, "pose": k}
            n += 1
    (sortie / "cle.json").write_text(json.dumps(cle, indent=1))
    print(n, "couples")


principal()
