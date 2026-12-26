"""Planche de contrôle : photo moyenne, étiquettes, reflet de près et de loin du miroir, relief. python -m labo.trace.voir <sortie.png> <rasters .pt>..."""

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch

from affinite_contexte.descripteurs import N_CANAUX, N_TEXTURE, TRANCHES


def carte(d, v):
    c = np.full(d["masque"].shape + v.shape[1:], np.nan)
    c[d["masque"].numpy()] = v
    return c


if __name__ == "__main__":
    fs = sys.argv[2:]
    b = len(TRANCHES)
    fig, ax = plt.subplots(len(fs), 6, figsize=(18, 3 * len(fs)), squeeze=False)
    for l, f in zip(ax, fs):
        d = torch.load(f, weights_only=False)
        x = d["x"].float().numpy()
        p = 2 + 2 * b + N_TEXTURE + b
        rgb = np.exp(x[N_CANAUX:].T)
        l[0].imshow(np.clip(carte(d, rgb / np.nanpercentile(rgb, 97)), 0, 1) ** 0.45)
        l[1].imshow(carte(d, d["e"].float().numpy()), cmap="tab10", vmin=0, vmax=9, interpolation="nearest")
        for k, i in ((2, p + 3), (3, p + 7)):
            l[k].imshow(carte(d, x[i]), cmap="viridis")
            l[k].set_title(f"reflet à {TRANCHES[i - p]} deg", fontsize=8)
        l[4].imshow(carte(d, x[2 + 2 * b]), cmap="magma")
        l[4].set_title("texture fine", fontsize=8)
        m = d["masque_px"].numpy()
        r = np.zeros(m.shape)
        r[m] = d["relief"][0].float().numpy()
        l[5].imshow(r, cmap="gray", vmin=-0.5, vmax=0.5)
        l[0].set_ylabel(f"{f[-12:-3]} K{d['K']} q{d['q']} v{d.get('vues')}", fontsize=8)
        for a in l:
            a.set_xticks([]), a.set_yticks([])
    fig.tight_layout()
    fig.savefig(sys.argv[1], dpi=60)
