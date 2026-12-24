"""Note la méthode à points et un réseau à affinités sur les mêmes scènes simulées, aux mêmes points, ou écrit ses étiquettes sur des caches.

python -m labo.points.juger sim <points.pt> <affinités.pt> --banque <dossier> [--n 60]
python -m labo.points.juger caches <points.pt> <sortie> --caches <dossiers> : étiquettes des 3 000 appuis de chaque cas de S (à noter sur le PC)."""

import argparse
import random
import time
from pathlib import Path

import numpy as np
import torch

from labo.points.reseau import ReseauPoints, etiqueter, points_de


def charger(f, dev):
    lu = torch.load(f, map_location=dev, weights_only=False)
    r = ReseauPoints(**lu["config"]).to(dev).eval()
    r.load_state_dict(lu["ema"])
    return r


@torch.no_grad()
def lire(res, lot, n, dev, tirages=4, graine=0):
    """Étiquette de `n` cellules. Plusieurs tirages de mesures : on garde le découpage qui ressemble le plus aux autres."""
    from donnees.evaluation import ari

    es = []
    for t in range(tirages):
        g = torch.Generator(dev).manual_seed(graine)
        x, i, _ = points_de(lot, n, 64, g)
        if t:
            x = points_de_memes(lot, n, graine, t, dev)
        with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
            es.append(etiqueter(res([x])[-1])[0].cpu().numpy())
    A = np.array([[ari(a, b) for b in es] for a in es])
    return es[int(A.sum(1).argmax())], i.cpu().numpy()


def points_de_memes(lot, n, graine, t, dev):
    """Les mêmes cellules, sous une autre permutation des couleurs et un autre repère 3D."""
    from dataclasses import replace

    perm = [(0, 1, 2), (1, 2, 0), (2, 0, 1), (0, 2, 1)][t % 4]
    g = torch.Generator(dev).manual_seed(graine)
    x, _, _ = points_de(replace(lot, Y=lot.Y[..., perm], Ya=lot.Ya[..., perm]), n, 64, g)
    Q = torch.linalg.qr(torch.randn(3, 3, generator=torch.Generator(dev).manual_seed(100 + t), device=dev))[0]
    x["P"] = x["P"] @ Q
    x["stat"][:, -10:-7], x["stat"][:, -7:-4] = x["stat"][:, -10:-7] @ Q, x["P"]
    return x


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode")
    p.add_argument("poids")
    p.add_argument("autre")
    p.add_argument("--banque", type=Path)
    p.add_argument("--caches", nargs="*")
    p.add_argument("--n", type=int, default=60)
    a = p.parse_args()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    res = charger(a.poids, dev)
    if a.mode == "caches":
        from affinite_contexte.descripteurs import depuis_cache
        from affinite_contexte.garde import GARDE_VERITE
        from labo.gpu import cas_de_s

        s = Path(a.autre)
        s.mkdir(parents=True, exist_ok=True)
        with GARDE_VERITE:
            for nom in cas_de_s()[:-1]:
                f = next(Path(d) / f"{nom}.npz" for d in a.caches if (Path(d) / f"{nom}.npz").exists())
                e, i = lire(res, depuis_cache(f, 8, dev), 3000, dev)
                np.savez(s / f"{nom}.npz", e=e, i=i)
        print("fini", len(cas_de_s()) - 1)
    else:
        from donnees.evaluation import ari
        from affinite_contexte.maillages import Banque
        from affinite_contexte.modele import rasteriser
        from affinite_contexte.simulateur import creer_decor, habiller
        from labo.commun import actuelle, cotes
        from labo.gpu import ParCadre, charger as charger_affinites
        from labo.relire import lire as lire_affinites

        autre = charger_affinites(a.autre, dev)
        autre = ParCadre(autre) if "globales" in autre.config else autre
        fond = Banque(a.banque, dev, "R176", controle=True)
        R = []
        for k in range(a.n):
            n = 7 * 10**6 + k
            decor = creer_decor(n, dev, 176) if k % 3 == 0 else fond.tirer(random.Random(n))
            lot, _, e = habiller(decor, n, 8, photo=True, p_recolore=0.0)
            e = torch.where(torch.bincount(e)[e] < 20, -1, e)
            t = time.time()
            ep, i = lire(res, lot, min(3000, len(e)), dev)
            t1 = time.time()
            r = rasteriser(lot)
            z, b = lire_affinites(autre, r, 8)
            carte = torch.full(r.masque.shape, -1, dtype=torch.long, device=dev)
            carte[lot.grille // lot.W, lot.grille % lot.W] = torch.arange(len(e), device=dev)
            place = torch.empty(len(e), dtype=torch.long, device=dev)
            place[carte[r.masque > 0]] = torch.arange(len(e), device=dev)
            ea = actuelle(cotes(z[:, place[torch.as_tensor(i, device=dev)]], b).cpu(), len(e), (0.0, 0.5, 1.0))
            v = e.cpu().numpy()[i]
            m, K = v >= 0, len(np.unique(v[v >= 0]))
            note = lambda x: float(ari(x[m], v[m])) if K > 1 else float(len(np.unique(x[m])) == 1)
            R.append([K, note(ep), len(np.unique(ep[m])), *(note(x) for x in ea), len(np.unique(ea[1]))])
            print(k, "K", K, "points", round(R[-1][1], 2), R[-1][2], "affinités", [round(x, 2) for x in R[-1][3:6]], R[-1][6], round(t1 - t, 1), "s", flush=True)
        R = np.array(R)
        for nom, m in (("tout", R[:, 0] > 0), ("plusieurs", R[:, 0] > 1), ("homogènes", R[:, 0] == 1)):
            print(nom, m.sum(), "points", R[m, 1].mean().round(3), "K juste", (R[m, 2] == R[m, 0]).mean().round(2), "affinités", R[m, 3:6].mean(0).round(3),
                  "K juste", (R[m, 6] == R[m, 0]).mean().round(2))
