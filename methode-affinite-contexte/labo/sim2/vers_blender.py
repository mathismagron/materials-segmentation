"""La même scène de l'usine dans Blender et dans le traceur : python -m labo.sim2.vers_blender <dossier> --graines 4000-4011 --blender ~/blender/blender

Fabrique les scènes, développe leurs tuiles pour Blender, rend une pose, puis compare : énergie, écart, et une planche côte à côte. Le verre n'existe pas dans `rendre.py` : ces scènes sont sautées."""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
import torch

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossier", type=Path)
    p.add_argument("--graines", default="4000-4011")
    p.add_argument("--blender", default=str(Path.home() / "blender/blender"))
    p.add_argument("--racine", default="~/s")
    p.add_argument("--echantillons", default="4096")
    a = p.parse_args()
    from labo.sim2 import traceur as T
    from labo.sim2.figures import tableau
    from labo.sim2.usine import Ressources, developper, fabriquer
    from labo.sim2.voir import tons
    from labo.trace.extraire import lire_pose

    res, S = Ressources(a.racine), {}
    lo, hi = map(int, a.graines.split("-"))
    for n in range(lo, hi + 1):
        desc, geo = fabriquer(n, res)
        if any(m.get("verre") for m in desc["mats"]):
            print(n, "verre, sautée")
            continue
        d = a.dossier / f"{n:05d}"
        d.mkdir(parents=True, exist_ok=True)
        np.savez(d / "geo.npz", **developper(desc, geo))
        (d / "scene.json").write_text(json.dumps(desc))
        S[n] = desc, geo
    subprocess.run([a.blender, "-b", "--factory-startup", "--python-exit-code", "1", "-P", "labo/trace/rendre.py", "--", str(a.dossier), "--gpu", "--echantillons", a.echantillons, "--poses", "1"],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    lignes, E = [], []
    for n, (desc, geo) in S.items():
        L, k = len(desc["I0"]), desc["cote"]
        b, m = lire_pose(a.dossier / f"{n:05d}/pose_0.exr", L)
        b = b.astype(np.float32)
        R, C = np.array(desc["R"])[:1], np.array(desc["C"])[:1]
        P, A = np.einsum("vij,lj->vli", R, np.array(desc["led_pos"])) + C[:, None], np.einsum("vij,lj->vli", R, np.array(desc["led_axe"]))
        y, x = np.mgrid[0:m.shape[0], 0:m.shape[1]]
        pix = np.stack([x.ravel(), y.ravel()], 1).astype(np.float32)
        z, _ = T.tracer_net(T.Scene(desc, geo), spp=128, R=torch.as_tensor(R, dtype=torch.float32, device="cuda"), C=torch.as_tensor(C, dtype=torch.float32, device="cuda"), focale=desc["focale"], centre=(k / 2 - 0.5,) * 2,
                            led_p=P, led_a=A, mu=desc["mu"], I0=desc["I0"], pixels=torch.as_tensor(pix, device="cuda"), vue=torch.zeros(len(pix), dtype=torch.long), ecretage=30.0)
        z = z.permute(1, 0, 2).reshape(L, *m.shape, 3).cpu().numpy()
        e = float(z[:, m].sum() / b[:, m].sum())
        moy = float(np.abs(z[:, m].mean(0) - b[:, m].mean(0)).sum() / b[:, m].mean(0).sum())
        E.append(e)
        print(n, desc["famille"], f"énergie {e:.3f}, écart de l'image toutes LED {moy:.3f} |", ", ".join(x["nom"] + ("/" + x["tuileA"][1] if "tuileA" in x else "") + ("+" + x["tuileB"][1] if "tuileB" in x else "") for x in desc["mats"])[:170], flush=True)
        yy, xx = np.nonzero(m)
        c = (slice(yy.min(), yy.max() + 1), slice(xx.min(), xx.max() + 1))
        une = int(np.argsort([np.median(b[j][m].mean(-1)) for j in range(L)])[int(0.6 * L)])
        ims = []
        for u, v in ((z.mean(0), b.mean(0)), (z[une], b[une])):
            u, v = u * m[..., None], v * m[..., None]
            blanc = max(1e-6, float(np.quantile(v[m].max(-1), 0.985)))
            ims += [tons(u[c], blanc), tons(v[c], blanc)]
        lignes.append((f"{desc['famille'].replace('_', ' ')}\n{n}", ims))
    tableau(lignes, ["simulateur, toutes les LED", "Blender", "simulateur, une LED", "Blender"], a.dossier / "planche.jpg", gauche=150)
    print("énergie moyenne", round(float(np.mean(E)), 3), "de", round(min(E), 3), "à", round(max(E), 3))
