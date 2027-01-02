"""Le juge de ressemblance (E259) : un petit classifieur dit « photo » ou « copie » d'après ce que lisent nos réseaux. 0,5 : il ne sait pas.

    python -m labo.jumeaux.juger <sortie.json> --objets moka_pot,rock,... --copies A [--familles mesures,relief,pixels,avis,dino] [--racine ~/s]

Un échantillon est une fenêtre de 32 pixels de côté, au même endroit sur la photo et sur la copie. Le juge apprend sur tous les objets sauf un, et se note sur celui-là (aire sous la courbe, et justesse au seuil 0,5).
Familles : `mesures` (moyenne et écart-type des canaux, sans ceux de pure géométrie), `relief` (pentes lues au pixel : force, queue, spectre), `pixels` (photo de base et photos à une lampe : spectre, contraste, couleur),
`avis` (description de P9), `cnn` (un petit réseau à convolutions sur les fenêtres elles-mêmes, photos et relief).
Témoin : les mêmes photos, la moitié des poses de chaque objet appelées « copie » au hasard. Il doit rester à 0,5.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch import nn

from labo.jumeaux.confronter import dossier

COTE, DEV = 32, "cuda" if torch.cuda.is_available() else "cpu"


def spectre(x):
    """Spectre radial [n, 8] en logarithme de fenêtres [n, h, h], ôtées de leur moyenne."""
    n, h = x.shape[0], x.shape[-1]
    f = torch.fft.rfft2((x - x.mean((1, 2), keepdim=True)) * torch.hann_window(h, device=x.device)[:, None] * torch.hann_window(h, device=x.device)).abs() ** 2
    k = torch.hypot(torch.fft.fftfreq(h, device=x.device)[:, None], torch.fft.rfftfreq(h, device=x.device)[None])
    b = (k / 0.5 * 8).long().clamp(max=7)
    return torch.stack([torch.log(f[:, b == i].mean(1) + 1e-7) for i in range(8)], 1)


def fenetres(racine, version, objet, verite=True):
    """Par fenêtre : dict de familles [n, d], matière [n], pose [n], images [n, c, 32, 32]."""
    from labo.reel.cotes import verite_de

    D, L = dossier(racine, version, objet), []
    for f in sorted((D / "refs").glob(f"{objet}_*__0.pt")):
        d = torch.load(f, weights_only=False)
        mp, q = d["masque_px"].to(DEV), int(d["q"])
        H, W = mp.shape
        try:
            e = verite_de(f.stem.rsplit("__", 1)[0], d)[0] if verite else None
        except (KeyError, FileNotFoundError):
            e = None
        carte = lambda x, m: torch.zeros(x.shape[0], *m.shape, device=DEV).masked_scatter_(m.expand(x.shape[0], *m.shape), x.to(DEV).float())
        mc = d["masque"].to(DEV)
        X = carte(torch.cat([d["x"].float(), d["plus"].float()]) if "plus" in d else d["x"].float(), mc)
        rel = carte(d["relief"].float()[:2], mp)
        im = []
        for s in ("base", "l0", "l1", "l2", "l3"):
            z = torch.from_numpy(np.asarray(Image.open(D / "photos" / f"{f.stem}_{s}.png"))).to(DEV).float() / 255
            t = torch.zeros(H, W, 3, device=DEV)
            h_, w_ = min(H, z.shape[0]), min(W, z.shape[1])
            t[:h_, :w_] = z[:h_, :w_]
            im.append(t.permute(2, 0, 1))
        im = torch.cat(im)
        with np.load(D / "avis/P9v" / f"{f.stem}.npz") as z:
            av = carte(torch.from_numpy(z["tete"].astype(np.float32)).T, mc)
        et = torch.zeros(1, *mc.shape, device=DEV)
        et[:, mc] = torch.as_tensor(np.maximum(e, 0) if e is not None else np.ones(int(mc.sum())), device=DEV, dtype=torch.float32)
        for y in range(0, H - COTE + 1, COTE):
            for x in range(0, W - COTE + 1, COTE):
                if mp[y:y + COTE, x:x + COTE].float().mean() > 0.97:
                    c = (slice(y // q, (y + COTE) // q), slice(x // q, (x + COTE) // q))
                    m = mc[c]
                    t = et[0][c][m]
                    L.append((X[:, c[0], c[1]][:, m], rel[:, y:y + COTE, x:x + COTE], im[:, y:y + COTE, x:x + COTE], av[:, c[0], c[1]][:, m], int(t.mode().values) if (t == t.mode().values).float().mean() > 0.9 else 0, int(d["ref"])))
    if not L:
        return None
    rel, im = torch.stack([l[1] for l in L]), torch.stack([l[2] for l in L])
    stats = lambda z: torch.cat([z.mean(1), z.std(1)])
    F = {"mesures": torch.stack([stats(l[0]) for l in L]), "avis": torch.stack([stats(l[3]) for l in L])}
    r = rel.flatten(2)
    F["relief"] = torch.cat([r.std(2).clamp_min(1e-4).log(), ((r - r.mean(2, keepdim=True)) ** 4).mean(2) / r.var(2).clamp_min(1e-6) ** 2 / 10, spectre(rel[:, 0]), spectre(rel[:, 1])], 1)
    g = im.view(len(im), 5, 3, COTE, COTE)
    gris = torch.log(g.mean(2) + 0.02)
    teinte = torch.log(g[:, :, [0, 2]].mean((3, 4)) + 0.02) - torch.log(g[:, :, 1:2].mean((3, 4)) + 0.02)
    F["pixels"] = torch.cat([spectre(gris[:, k]) for k in range(5)] + [gris.flatten(2).std(2), teinte.flatten(1)], 1)
    return {"F": {k: v.cpu() for k, v in F.items()}, "mat": np.array([l[4] for l in L]), "pose": np.array([l[5] for l in L]), "im": torch.cat([im, rel.clamp(-1, 1)], 1).half().cpu()}


def aire(s, y):
    o = np.argsort(s, kind="stable")
    r = np.empty(len(s))
    r[o] = np.arange(1, len(s) + 1)
    n = y.sum()
    return float((r[y == 1].sum() - n * (n + 1) / 2) / max(n * (len(y) - n), 1))


class Conv(nn.Module):
    def __init__(self, c):
        super().__init__()
        b = lambda i, o: nn.Sequential(nn.Conv2d(i, o, 3, 1, 1), nn.GroupNorm(4, o), nn.GELU(), nn.Conv2d(o, o, 3, 2, 1), nn.GroupNorm(4, o), nn.GELU())
        self.r = nn.Sequential(b(c, 32), b(32, 64), b(64, 96), nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Dropout(0.3), nn.Linear(96, 1))

    def forward(self, x):
        return self.r(x)[:, 0]


def apprendre(X, y, poids, Xt, cnn=False, tours=300, graine=0):
    """Apprend sur (X, y), rend le score sur Xt. `poids` : chaque objet pèse autant."""
    torch.manual_seed(graine)
    X, Xt, y, p = X.to(DEV).float(), Xt.to(DEV).float(), torch.as_tensor(y, device=DEV).float(), torch.as_tensor(poids, device=DEV).float()
    if not cnn:
        m, s = X.mean(0), X.std(0).clamp_min(1e-4)
        X, Xt = ((X - m) / s).clamp(-6, 6), ((Xt - m) / s).clamp(-6, 6)
    net = (Conv(X.shape[1]) if cnn else nn.Sequential(nn.Dropout(0.2), nn.Linear(X.shape[1], 64), nn.GELU(), nn.Dropout(0.4), nn.Linear(64, 1), nn.Flatten(0))).to(DEV)
    opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=0.02)
    g = torch.Generator(DEV).manual_seed(graine)
    for k in range(tours):
        for z in opt.param_groups:
            z["lr"] = 2e-3 * (1 - k / tours)
        i = torch.multinomial(p, min(512, len(p)), True, generator=g)
        b = X[i]
        if cnn and k % 2:
            b = b.flip(-1)
        perte = nn.functional.binary_cross_entropy_with_logits(net(b), y[i])
        opt.zero_grad(), perte.backward(), opt.step()
    net.eval()
    with torch.no_grad():
        return torch.cat([net(z) for z in Xt.split(2048)]).cpu().numpy()


def juger(photos, copies, familles, graine=0):
    """{famille: {objet: (aire, justesse, {matière: aire})}}, chaque objet jugé par un juge qui ne l'a pas vu."""
    O, R = [o for o in photos if o in copies], {}
    for fam in familles:
        cnn = fam == "cnn"
        prendre = lambda d: d["im"] if cnn else d["F"][fam]
        R[fam] = {}
        for o in O:
            X, y, p = [], [], []
            for a in O:
                if a != o:
                    for d, c in ((photos[a], 0), (copies[a], 1)):
                        X.append(prendre(d)), y.append(np.full(len(d["mat"]), c)), p.append(np.full(len(d["mat"]), 1 / len(d["mat"])))
            s = apprendre(torch.cat(X), np.concatenate(y), np.concatenate(p), torch.cat([prendre(photos[o]), prendre(copies[o])]), cnn, 600 if cnn else 300, graine)
            t, m = np.r_[np.zeros(len(photos[o]["mat"])), np.ones(len(copies[o]["mat"]))], np.r_[photos[o]["mat"], copies[o]["mat"]]
            R[fam][o] = (aire(s, t), float(((s > 0) == t).mean()), {int(k): aire(s[m == k], t[m == k]) for k in np.unique(m[m > 0]) if ((m == k) & (t == 0)).sum() >= 12 and ((m == k) & (t == 1)).sum() >= 12})
    return R


def temoin(photos, graine):
    """Les photos seules : la moitié des poses de chaque objet devient « copie »."""
    h, A, B = np.random.default_rng(graine), {}, {}
    for o, d in photos.items():
        poses = np.unique(d["pose"])
        c = np.isin(d["pose"], h.permutation(poses)[: len(poses) // 2])
        for dest, k in ((A, ~c), (B, c)):
            dest[o] = {"F": {f: v[torch.as_tensor(k)] for f, v in d["F"].items()}, "im": d["im"][torch.as_tensor(k)], "mat": d["mat"][k], "pose": d["pose"][k]}
    return A, B


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path)
    p.add_argument("--objets", required=True), p.add_argument("--copies", default="A")
    p.add_argument("--familles", default="mesures,relief,pixels,avis,cnn"), p.add_argument("--racine", type=Path, default=Path.home() / "s")
    a = p.parse_args()
    O, familles, tout = a.objets.split(","), a.familles.split(","), {}
    photos = {o: d for o in O if (d := fenetres(a.racine, "photo", o)) is not None}
    R = [juger(*temoin(photos, g), familles, g) for g in range(3)]
    for f in familles:
        x = [np.mean([v[0] for v in r[f].values()]) for r in R]
        print(f"témoin, deux moitiés de photos : {f:8s} aire {np.mean(x):.3f} ({min(x):.3f} à {max(x):.3f})", flush=True)
        tout.setdefault("temoin", {})[f] = x
    for v in a.copies.split(","):
        copies = {o: d for o in O if (dossier(a.racine, v, o) / "avis/P9v").exists() and (d := fenetres(a.racine, v, o)) is not None}
        r = juger(photos, copies, familles)
        tout[v] = r
        for f in familles:
            x = r[f]
            print(f"copie {v} {f:8s} aire {np.mean([z[0] for z in x.values()]):.3f} justesse {np.mean([z[1] for z in x.values()]):.3f} | " + " ".join(f"{o} {z[0]:.2f}" for o, z in x.items()), flush=True)
        # quels canaux trahissent la copie : écart moyen photo et copie au même endroit, en écarts-types de la photo, même signe partout
        D = []
        for o in copies:
            A, B = photos[o]["F"]["mesures"], copies[o]["F"]["mesures"]
            D.append(((B.mean(0) - A.mean(0)) / A.std(0).clamp_min(1e-3)).numpy())
        D = np.stack(D)
        t = np.abs(D.mean(0)) / (D.std(0) + 0.15)
        print("   canaux les plus trahis :", " ".join(f"{i % (D.shape[1] // 2)}{'s' if i >= D.shape[1] // 2 else 'm'}:{D.mean(0)[i]:+.2f}" for i in np.argsort(-t)[:16]))
    a.sortie.write_text(json.dumps(tout, default=float))


if __name__ == "__main__":
    principal()
