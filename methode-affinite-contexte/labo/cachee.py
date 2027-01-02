"""Chantier 2 (E261) : la lampe cachée. Un réseau voit un objet sous quelques lampes et prédit la photo sous une autre. Aucune étiquette, que de vraies photos.

    python -m labo.cachee preparer <jeu> <objet> <tier> <sortie> [--poses 0,5,...]        photos ramenées à l'éclairement de leur lampe, et géométrie par pixel
    python -m labo.cachee apprendre <sortie.pt> --donnees <dossier> --objets a,b [--forme] [--pas 20000]
    python -m labo.cachee juger <poids.pt> --objets moka_pot,... [--racine ~/s]              la description sépare-t-elle mieux les vraies matières que P9 et D1 ?

Pour prédire le reflet sous une lampe jamais vue, le réseau doit savoir de quoi la surface est faite. Ce savoir est rangé dans `z`, une description par pixel qui ne connaît pas la lampe demandée.
La couleur de base et la géométrie sont données à part au décodeur : `z` n'a pas à les porter. Témoin `--forme` : le même décodeur sans `z`, donc la couleur et la forme seules.
"""

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

DEV = "cuda" if torch.cuda.is_available() else "cpu"
D_Z, C_GEO = 32, 9


def preparer(a):
    from labo.jumeaux.objet import Objet

    o = Objet(a.jeu, a.objet, a.tier, a.pas, lire_verite=False)
    d = a.sortie / a.objet
    d.mkdir(parents=True, exist_ok=True)
    for k in a.poses or list(o.s.poses):
        if (d / f"{k:02d}.pt").exists():
            continue
        v = o.vue(k, marge=0)
        c, n = v["cadre"], len(v["pix"])
        h, w = c[1] - c[0], c[3] - c[2]
        R = torch.as_tensor(o.camera(k)[0], dtype=torch.float32, device=DEV)  # colonnes : axes de la caméra
        J = (math.pi * v["I"] / v["E"][..., None]).clamp(0, 30)
        place = torch.as_tensor((v["y"] - c[0]) * w + v["x"] - c[2], device=DEV)
        plein = lambda x: torch.zeros(h * w, *x.shape[1:], dtype=x.dtype, device=DEV).index_copy_(0, place, x).view(h, w, *x.shape[1:])
        torch.save({"J": plein(J.half()).permute(2, 3, 0, 1).contiguous().cpu(), "ok": plein(v["ok"]).permute(2, 0, 1).cpu(), "N": plein((v["N"] @ R).half()).permute(2, 0, 1).cpu(), "V": plein((v["v"] @ R).half()).permute(2, 0, 1).cpu(),
                    "l": plein((v["l"] @ R).half()).permute(2, 3, 0, 1).contiguous().cpu(), "m": plein(v["face"] >= 0).cpu(), "cadre": c, "pose": k, "n": n}, d / f"{k:02d}.pt")
        print(a.objet, k, h, w, flush=True)


def geometrie(N, V, l):
    """[B, C_GEO, h, w] : la place de la lampe autour de la normale et de la vue, sans rien qui dépende de l'appareil."""
    H = F.normalize(V + l, dim=1)
    p = lambda a, b: (a * b).sum(1, keepdim=True)
    nl, nv, nh, vh = p(N, l), p(N, V), p(N, H), p(V, H)
    tl, tv = F.normalize(l - nl * N, dim=1, eps=1e-3), F.normalize(V - nv * N, dim=1, eps=1e-3)
    th = torch.acos(nh.clamp(-1, 0.99999))
    d = H - nh * N
    return torch.cat([nl, nv, nh, vh, p(tl, tv), torch.exp(-((th / 0.08) ** 2)), torch.exp(-((th / 0.25) ** 2)), d[:, :2]], 1)


def bloc(i, o, pas=1):
    return nn.Sequential(nn.Conv2d(i, o, 3, pas, 1), nn.GroupNorm(8, o), nn.GELU(), nn.Conv2d(o, o, 3, 1, 1), nn.GroupNorm(8, o), nn.GELU())


class Cachee(nn.Module):
    def __init__(self, c=48, forme=False):
        super().__init__()
        self.forme = forme
        self.lampe = nn.Sequential(bloc(3 + C_GEO + 1, c), nn.Conv2d(c, c, 1))
        self.e1, self.e2, self.e3 = bloc(2 * c, 2 * c, 2), bloc(2 * c, 3 * c, 2), bloc(3 * c, 4 * c, 2)
        self.d2, self.d1, self.d0 = bloc(7 * c, 3 * c), bloc(5 * c, 2 * c), bloc(4 * c, 2 * c)
        self.z = nn.Conv2d(2 * c, D_Z, 1)
        q = lambda i, o: nn.Sequential(nn.Conv2d(i, o, 1), nn.GELU())
        self.dec = nn.Sequential(q(D_Z + C_GEO + 3, 128), q(128, 128), q(128, 128), nn.Conv2d(128, 3, 1))

    def decrire(self, x, ok, geo):
        """`x` [B, K, 3, h, w] : écart en logarithme à la couleur de base, `ok` [B, K, h, w], `geo` [B, K, C, h, w]."""
        B, K = x.shape[:2]
        t = self.lampe(torch.cat([x * ok[:, :, None], geo, ok[:, :, None]], 2).flatten(0, 1)).view(B, K, -1, *x.shape[-2:])
        p = ok[:, :, None]
        moy = (t * p).sum(1) / p.sum(1).clamp_min(1)
        haut = torch.where(p > 0, t, torch.full_like(t, -1e4)).amax(1)
        t = torch.cat([moy, torch.where(haut < -1e3, 0.0, haut)], 1)
        a = self.e1(t)
        b = self.e2(a)
        c = self.e3(b)
        up = lambda q, r: F.interpolate(q, size=r.shape[-2:], mode="bilinear", align_corners=False)
        c = self.d2(torch.cat([up(c, b), b], 1))
        c = self.d1(torch.cat([up(c, a), a], 1))
        return self.z(self.d0(torch.cat([up(c, t), t], 1)))

    def predire(self, z, geo, base):
        if self.forme:
            z = torch.zeros_like(z)
        return self.dec(torch.cat([z, geo, base], 1))


def base_de(J, ok, nl):
    """Logarithme de la couleur de base [B, 3, h, w] : quantile bas de J / cosinus sur les lampes montrées."""
    x = torch.where((ok > 0)[:, :, None] & (nl[:, :, None] > 0.2), J / nl.clamp_min(0.2)[:, :, None], torch.nan)
    b = torch.nanquantile(x.float(), 0.3, 1)
    return torch.log(torch.nan_to_num(b, 0.02).clamp(2e-3, 3))


class Photos:
    """Toutes les vues en mémoire de la carte, et des carrés tirés au hasard."""

    def __init__(self, dossier, objets, poses_max=None):
        self.V = []
        for o in objets:
            F_ = sorted((dossier / o).glob("*.pt"))
            self.V.append([torch.load(f, map_location=DEV) for f in F_[: poses_max or len(F_)]])

    def lot(self, n, cote, g):
        S = []
        while len(S) < n:
            o = self.V[int(torch.randint(len(self.V), (1,), generator=g))]
            v = o[int(torch.randint(len(o), (1,), generator=g))]
            h, w = v["m"].shape
            y, x = int(torch.randint(max(h - cote, 1), (1,), generator=g)), int(torch.randint(max(w - cote, 1), (1,), generator=g))
            s = (slice(y, y + cote), slice(x, x + cote))
            if h < cote or w < cote or v["m"][s].float().mean() < 0.6:
                continue
            lampes = torch.nonzero(v["ok"][(slice(None), *s)].float().mean((1, 2)) > 0.3)[:, 0]
            if len(lampes) >= 8:
                S.append((v, s, lampes))
        return S


def assembler(S, K, Q, g):
    """Carrés -> lampes montrées et lampes cachées, tournés et retournés au hasard avec leurs directions."""
    X = []
    for v, s, lampes in S:
        p = lampes[torch.randperm(len(lampes), generator=g)]
        i = torch.cat([p[torch.arange(K) % max(1, len(p) - Q)], p[-Q:]]).to(DEV)
        c = (slice(None), slice(None), *s)
        X.append((v["J"][i][c].float(), v["ok"][i][(slice(None), *s)].float(), v["N"][(slice(None), *s)].float(), v["V"][(slice(None), *s)].float(), v["l"][i][c].float()))
    return [torch.stack(x) for x in zip(*X)]


def passer(net, J, ok, N, V, l, K, teinte=None):
    B, T = J.shape[:2]
    rep = lambda x: x[:, None].expand(-1, T, -1, -1, -1).flatten(0, 1)
    geo = geometrie(rep(N), rep(V), l.flatten(0, 1)).view(B, T, C_GEO, *J.shape[-2:])
    if teinte is not None:
        J = J * teinte
    base = base_de(J[:, :K], ok[:, :K], geo[:, :K, 0])
    y = torch.log(J + 0.004) - base[:, None]
    z = net.decrire(y[:, :K], ok[:, :K], geo[:, :K])
    Q = T - K
    p = net.predire(z.repeat_interleave(Q, 0), geo[:, K:].flatten(0, 1), base.repeat_interleave(Q, 0)).view(B, Q, 3, *J.shape[-2:])
    return p, y[:, K:], ok[:, K:], z


def erreur(p, y, ok):
    """Écart absolu en logarithme, borné, là où la lampe éclaire."""
    e = (p - y.clamp(-4, 4)).abs().clamp(max=3) * ok[:, :, None]
    return e.sum() / (3 * ok.sum()).clamp_min(1)


def apprendre(a):
    torch.manual_seed(a.graine)
    g = torch.Generator().manual_seed(a.graine)
    O = a.objets.split(",")
    P, C = Photos(a.donnees, O), Photos(a.donnees, a.controle.split(",")) if a.controle else None
    net = Cachee(forme=a.forme).to(DEV)
    opt = torch.optim.AdamW(net.parameters(), a.lr, weight_decay=0.01)
    t0, suivi = time.time(), []
    for pas in range(a.pas):
        for z in opt.param_groups:
            z["lr"] = a.lr * min(1, (pas + 1) / 300) * 0.5 * (1 + math.cos(math.pi * pas / a.pas))
        K = int(torch.randint(4, 13, (1,), generator=g))
        x = assembler(P.lot(a.lot, a.cote, g), K, 4, g)
        teinte = torch.exp(0.5 * torch.randn(a.lot, 1, 3, 1, 1, device=DEV))  # la couleur ne dit rien de la matière
        with torch.autocast(DEV, dtype=torch.bfloat16):
            p, y, ok, _ = passer(net, *x, K, teinte)
        e = erreur(p.float(), y, ok)
        opt.zero_grad(), e.backward()
        nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        suivi.append(float(e.detach()))
        if pas % 500 == 499:
            s = f"{pas + 1} apprentissage {np.mean(suivi[-500:]):.4f}"
            if C:
                s += f" contrôle {noter(net, C):.4f}"
            print(s, f"{time.time() - t0:.0f} s", flush=True)
            torch.save({"net": net.state_dict(), "forme": a.forme, "objets": O, "pas": pas + 1}, a.sortie)


@torch.no_grad()
def noter(net, C, n=40):
    g, e = torch.Generator().manual_seed(5), []
    for _ in range(n):
        x = assembler(C.lot(8, 128, g), 8, 4, g)
        p, y, ok, _ = passer(net, *x, 8)
        e.append(float(erreur(p.float(), y, ok)))
    return float(np.mean(e))


@torch.no_grad()
def decrire_vue(net, v, K=12, tirages=4, graine=0):
    """z [D_Z, h, w] d'une vue entière, moyenne de plusieurs choix de lampes."""
    g, s = torch.Generator().manual_seed(graine), 0
    h, w = v["m"].shape
    hh, ww = -(-h // 8) * 8, -(-w // 8) * 8
    b = lambda x: F.pad(x, (0, ww - w, 0, hh - h))
    lampes = torch.nonzero(v["ok"].float().mean((1, 2)) > 0.1)[:, 0]
    for _ in range(tirages):
        i = lampes[torch.randperm(len(lampes), generator=g).to(lampes.device)[:K]]
        x = [b(q.float())[None].to(DEV) for q in (v["J"][i], v["ok"][i].float(), v["N"], v["V"], v["l"][i])]
        rep = lambda q: q[:, None].expand(-1, len(i), -1, -1, -1).flatten(0, 1)
        geo = geometrie(rep(x[2]), rep(x[3]), x[4].flatten(0, 1)).view(1, len(i), C_GEO, hh, ww)
        base = base_de(x[0], x[1], geo[:, :, 0])
        s = s + net.decrire(torch.log(x[0] + 0.004) - base[:, None], x[1], geo)[0]
    return (s / tirages)[:, :h, :w]


def juger(a):
    """Aire « même matière » entre cellules d'une même photo, pour z, P9 et D1, sur les mêmes couples. La métrique de z s'apprend sans étiquette : ce qui varie entre cellules voisines ne compte pas."""
    from labo.jumeaux.juger import aire
    from labo.reel.cotes import verite_de

    c = torch.load(a.poids, map_location=DEV)
    net = Cachee(forme=c["forme"]).to(DEV).eval()
    net.load_state_dict(c["net"])
    tout = {}
    for o in a.objets.split(","):
        D, S = a.racine / "finale_j60" / o, {}
        for f in sorted((D / "refs").glob(f"{o}_*__0.pt")):
            d = torch.load(f, weights_only=False)
            g_ = a.donnees / o / f"{int(d['ref']):02d}.pt"
            if not g_.exists():
                continue
            v = torch.load(g_)
            z = decrire_vue(net, v)
            h, w, q = (int(x) for x in d["place"]["forme"])
            y0, x0 = d["place"]["origine"]
            cel = torch.as_tensor(np.sort(d["place"]["cellules"]))
            cy, cx = (cel // w) * q + q // 2 + int(y0) - v["cadre"][0], (cel % w) * q + q // 2 + int(x0) - v["cadre"][2]
            bon = (cy >= 0) & (cy < z.shape[1]) & (cx >= 0) & (cx < z.shape[2])
            zc = torch.zeros(len(cel), D_Z)
            zm = F.avg_pool2d(z[None], 2 * q + 1, 1, q)[0]
            zc[bon] = zm[:, cy[bon].to(DEV), cx[bon].to(DEV)].T.float().cpu()
            e = verite_de(f.stem.rsplit("__", 1)[0], d)[0]
            # métrique : covariance des écarts entre cellules proches
            i = torch.arange(len(cel) - 1)
            pr = i[((cel[1:] - cel[:-1]) == 1) & bon[1:] & bon[:-1]]
            dz = zc[pr + 1] - zc[pr]
            W = torch.linalg.cholesky(torch.linalg.inv(dz.T @ dz / len(dz) + 1e-3 * torch.eye(D_Z)))
            avis = {"z": zc @ W}
            for n, s in (("P9v", "avis/P9v"), ("D1c", "z/D1c")):
                if (D / s / f"{f.stem}.npz").exists():
                    with np.load(D / s / f"{f.stem}.npz") as r:
                        avis[n] = torch.from_numpy(r["tete" if "tete" in r.files else "z"].astype(np.float32))
            h_ = np.random.default_rng(0)
            M = [m for m in np.unique(e[(e > 0) & bon.numpy()]) if ((e == m) & bon.numpy()).sum() >= 60]
            if len(M) < 2:
                continue
            t = {m: h_.choice(np.flatnonzero((e == m) & bon.numpy()), 200) for m in M}
            for n, x in avis.items():
                meme = np.concatenate([-(x[t[m][:100]] - x[t[m][100:]]).pow(2).sum(1).numpy() for m in M])
                autre = np.concatenate([-(x[t[m][:100]] - x[t[k][:100]]).pow(2).sum(1).numpy() for m in M for k in M if m < k])
                S.setdefault(n, []).append(aire(np.r_[autre, meme], np.r_[np.zeros(len(autre)), np.ones(len(meme))]))
        tout[o] = {n: float(np.mean(x)) for n, x in S.items()}
        print(o, {n: round(x, 3) for n, x in tout[o].items()}, flush=True)
    print("moyenne", {n: round(float(np.mean([t[n] for t in tout.values() if n in t])), 3) for n in ("z", "P9v", "D1c")})
    if a.sortie:
        a.sortie.write_text(json.dumps(tout))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    q = s.add_parser("preparer")
    q.add_argument("jeu"), q.add_argument("objet"), q.add_argument("tier"), q.add_argument("sortie", type=Path)
    q.add_argument("--poses", type=lambda x: [int(y) for y in x.split(",")]), q.add_argument("--pas", type=float)
    q.set_defaults(faire=preparer)
    q = s.add_parser("apprendre")
    q.add_argument("sortie", type=Path), q.add_argument("--donnees", type=Path, required=True), q.add_argument("--objets", required=True), q.add_argument("--controle")
    q.add_argument("--forme", action="store_true"), q.add_argument("--pas", type=int, default=20000), q.add_argument("--lot", type=int, default=8), q.add_argument("--cote", type=int, default=128)
    q.add_argument("--lr", type=float, default=4e-4), q.add_argument("--graine", type=int, default=0)
    q.set_defaults(faire=apprendre)
    q = s.add_parser("juger")
    q.add_argument("poids", type=Path), q.add_argument("--objets", required=True), q.add_argument("--donnees", type=Path, required=True)
    q.add_argument("--racine", type=Path, default=Path.home() / "s"), q.add_argument("--sortie", type=Path)
    q.set_defaults(faire=juger)
    a = p.parse_args()
    a.faire(a)
