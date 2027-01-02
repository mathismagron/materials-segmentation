"""E263 : nos lois de matière ajustées sur de vraies matières mesurées, une par une.

    python -m labo.jumeaux.ajuster btf <dossier .btf> <rebonds.json> <sortie.json>         84 matières d'UBO2014
    python -m labo.jumeaux.ajuster merl <dossier .binary> <sortie.json>                     100 matières de MERL

Chaque matière garde les sept nombres de notre modèle (deux lobes, leur poids, F0, rugosité du diffus, duvet et sa rugosité) qui redonnent le mieux sa réflectance moyenne, vues à moins de 50 degrés et lampes à moins de 65.
Le relief déjà mesuré (E260) est mis à part : la réflectance se moyenne sur une loi de pentes de cette force, pour ne pas le compter deux fois quand la tuile sera posée.
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np
import torch

DEV = "cuda" if torch.cuda.is_available() else "cpu"
NOMS = ("r1", "ratio2", "w2", "f0", "sigma", "sheen", "sheen_r")
BAS = torch.tensor([math.log(0.05), math.log(1.05), 0.0, math.log(0.01), 0.0, 0.0, 0.2])
HAUT = torch.tensor([math.log(1.0), math.log(6.0), 0.95, math.log(0.95), 1.0, 1.0, 0.9])


def tables():
    with np.load(Path(__file__).parent.parent / "sim2/tables_cycles.npz") as z:
        s = torch.as_tensor(z["sheen"], dtype=torch.float32, device=DEV)
    return s.view(-1, 32, 32)  # [3, rugosité, cosinus]


def lire2(t, x, y):
    """Table [32, 32] en bilinéaire : `x` (cosinus) varie le plus vite."""
    x, y = x.clamp(0, 1) * 31, y.clamp(0, 1) * 31
    i, j = x.long().clamp(max=30), y.long().clamp(max=30)
    a, b = x - i, y - j
    return (t[j, i] * (1 - a) + t[j, i + 1] * a) * (1 - b) + (t[j + 1, i] * (1 - a) + t[j + 1, i + 1] * a) * b


def eon(nl, nv, lv, sigma, rho):
    k = math.pi / 2 - 2 / 3
    a = 1 / (math.pi + sigma * k)
    b = sigma * a
    G = lambda c: (s := (1 - c * c).clamp_min(1e-8).sqrt()) * (torch.acos(c.clamp(-0.9999, 0.9999)) - 2 / 3 - s * c) + (2 / 3) * (s / c.clamp_min(1e-4)) * (1 - s**3)
    eavg = a * math.pi + (2 * math.pi - 5.6) / 3 * b
    ems = (1 / math.pi) * rho * rho * (eavg / (1 - eavg).clamp_min(1e-6)) / (1 - rho * (1 - eavg))
    t = lv - nl * nv
    t = torch.where(t > 0, t / torch.maximum(nl, nv).clamp_min(1e-6), t)
    return nl * rho * (a + b * t + ems * (1 - (a * math.pi + b * G(nv))) * (1 - (a * math.pi + b * G(nl))))


def modele(q, rho, V, L, pentes, efface, moyenne=True):
    """Réflectance fois cosinus de la lampe [m, n, 3] de `m` matières aux `n` couples (V, L) [n, 3], moyennée sur des pentes [m, p, 2]. `q` [m, 7] réel, `rho` [m, 3], `efface` [m] : f d'E260."""
    r1, ratio, w2, f0, sigma, sheen, sr = q.unbind(1)
    r2 = (r1 * ratio).clamp(max=1)
    N = lambda e: torch.nn.functional.normalize(torch.cat([-pentes * e, torch.ones_like(pentes[..., :1])], -1), dim=-1)  # [m, p, 3]
    Ns = N(1.0)
    H = torch.nn.functional.normalize(V + L, dim=-1)
    d = lambda A, B: torch.einsum("mpk,nk->mpn", A, B)
    nl, nv, nh = d(Ns, L).clamp_min(1e-4), d(Ns, V).clamp_min(1e-3), d(Ns, H).clamp(0, 1)
    vh = (V * H).sum(-1).clamp(0, 1)
    c = lambda x: x[:, None, None]
    F = c(f0) + (1 - c(f0)) * (1 - vh) ** 5
    s = 0
    for r, w in ((r1, 1 - w2), (r2, w2)):
        a2 = c(r.clamp_min(0.03)) ** 4
        D = a2 / (math.pi * (nh * nh * (a2 - 1) + 1) ** 2)
        g = lambda x: 0.5 * ((1 + a2 * (1 / (x * x) - 1)).sqrt() - 1)
        s = s + c(w) * D / (4 * nv * (1 + g(nv) + g(nl)))
    spec = (F * s)[..., None]
    T = modele.tables
    R = lire2(T[2], nv, c(sr).expand_as(nv))
    sh = c(sheen) * R
    A, B = lire2(T[0], nv, c(sr).expand_as(nv)), lire2(T[1], nv, c(sr).expand_as(nv))
    t = torch.nn.functional.normalize(V[None, None] - nv[..., None] * Ns[:, :, None], dim=-1, eps=1e-4)
    Lb = L[None, None].expand(*nv.shape, 3)
    wx, wz = (Lb * t).sum(-1), nl
    wy2 = (1 - wx**2 - wz**2).clamp_min(0)
    l2 = (A * wx + B * wz) ** 2 + A * A * wy2 + wz * wz
    duvet = (sh * wz / math.pi * (A / l2.clamp_min(1e-9)) ** 2)[..., None]
    reste = (1 - sh) * (1 - (c(f0) + (1 - c(f0)) * 0.05))
    dif = torch.stack([eon(d(N((1 - efface * rho[:, k])[:, None, None]), L).clamp_min(1e-4), nv, (V * L).sum(-1)[None, None], c(sigma), c(rho[:, k])) for k in range(3)], -1)
    y = dif * reste[..., None] + spec * (1 - sh)[..., None] + duvet
    return y.mean(1) if moyenne else y


def ajuster(Y, V, L, s_pente, efface, metal, tours=900, departs=6):
    """`Y` [m, n, 3] réflectance fois cosinus. Rend q [m, 7], rho, erreur médiane en logarithme."""
    modele.tables = tables()
    m, g = len(Y), torch.Generator(DEV).manual_seed(0)
    bas, haut = BAS.to(DEV), HAUT.to(DEV).clone()
    u = torch.linspace(0.5 / 24, 1 - 0.5 / 24, 24, device=DEV)
    ang = torch.arange(24, device=DEV) * 2.399963
    P = (torch.sqrt(-2 * torch.log(1 - u))[:, None] * torch.stack([ang.cos(), ang.sin()], 1))[None] * s_pente[:, None, None]  # pentes gaussiennes, 24 tirages réguliers
    cos = L[:, 2].clamp_min(0.05)
    base = torch.quantile(Y / cos[None, :, None], 0.3, 1) * math.pi
    mieux = [torch.full((m,), 1e9, device=DEV), torch.zeros(m, 7, device=DEV), torch.zeros(m, 3, device=DEV)]
    plancher = 0.01 * Y.mean((1, 2), keepdim=True)
    for dep in range(departs):
        z = torch.logit(torch.rand(m, 7, generator=g, device=DEV) * 0.6 + 0.2).requires_grad_()
        r = torch.logit((base * torch.where(metal & bool(dep % 2), 0.05, 0.9)[:, None]).clamp(0.003, 0.95)).detach().requires_grad_()
        f = torch.zeros(m, 3, device=DEV, requires_grad=True)
        opt = torch.optim.Adam([{"params": [z, f], "lr": 0.05}, {"params": [r], "lr": 0.03}])
        for k in range(tours):
            for x in opt.param_groups:
                x["lr"] = x["lr"] * (0.997 if k > tours // 2 else 1)
            q = bas + (haut - bas) * torch.sigmoid(z)
            q = torch.stack([q[:, 0].exp(), q[:, 1].exp(), q[:, 2], q[:, 3].exp(), q[:, 4], q[:, 5], q[:, 6]], 1)
            y = modele(q, torch.sigmoid(r), V, L, P, efface)
            e = (torch.log(y + plancher) - torch.log(Y.clamp_min(0) + plancher)).abs()
            # Un reflet blanc plus fort que celui d'un verre, ou un duvet, doit se payer : sans cela le canal le plus sombre d'un tissu coloré passe tout entier pour du reflet (`labo.jumeaux.blanc`)
            perte = e.mean((1, 2)) + ~metal * (0.012 * torch.log(q[:, 3] / 0.045) ** 2 + 0.03 * q[:, 5])
            opt.zero_grad(), perte.sum().backward(), opt.step()
        with torch.no_grad():
            b = perte < mieux[0]
            for d, x in zip(mieux, (perte, q, torch.sigmoid(r))):
                d[b] = x.detach()[b]
    with torch.no_grad():
        e = (torch.log(modele(mieux[1], mieux[2], V, L, P, efface) + plancher) - torch.log(Y.clamp_min(0) + plancher)).abs()
    return mieux[1], mieux[2], e.flatten(1).median(1).values, e.mean((1, 2))


def contraste(q, rho, s_pente, efface, n=160):
    """[m, 3] : contraste de l'ombrage entre deux lampes opposées à 50 degrés, vu de face, tel que `rebonds.py` le mesure, reflet compris."""
    u = (torch.arange(n, device=DEV) + 0.5) / n
    ang = torch.arange(n, device=DEV) * 2.399963
    P = (torch.sqrt(-2 * torch.log(1 - u))[:, None] * torch.stack([ang.cos(), ang.sin()], 1))[None] * s_pente[:, None, None]
    c = []
    for p in (0.3, 1.2, 2.2, 2.9):
        t = math.radians(50)
        L = torch.tensor([[math.sin(t) * math.cos(p), math.sin(t) * math.sin(p), math.cos(t)], [-math.sin(t) * math.cos(p), -math.sin(t) * math.sin(p), math.cos(t)]], device=DEV)
        y = modele(q, rho, torch.tensor([[0.0, 0, 1]], device=DEV).expand(2, 3), L, P, efface, moyenne=False)  # [m, n, 2, 3]
        y = y / y.mean(1, keepdim=True)
        c.append((y[:, :, 0] - y[:, :, 1]).std(1) / 2)
    return torch.stack(c).mean(0)


def force_et_effacement(q, rho, C, classes, F=np.linspace(0, 1, 21)):
    """Le reflet étant connu : `f` de chaque classe et pente de chaque matière qui redonnent le contraste mesuré `C` [m, 3] des trois canaux. Rend f par classe, pentes, et l'erreur entre canaux sans et avec effacement."""
    S = torch.linspace(0.02, 1.0, 50, device=DEV)
    f_, s_, avant, apres = {}, torch.zeros(len(C), device=DEV), {}, {}
    for c in sorted(set(classes)):
        i = torch.tensor([k for k, x in enumerate(classes) if x == c], device=DEV)
        essais = []
        for f in F:
            e = torch.full((len(i),), float(f), device=DEV)
            T = torch.stack([contraste(q[i], rho[i], s.expand(len(i)), e) for s in S])  # [s, m, 3]
            d = T.clamp_min(1e-4).log() - C[i].clamp_min(1e-4).log()
            j = d.mean(-1).abs().argmin(0)
            r = d[j, torch.arange(len(i), device=DEV)]
            col = torch.tensor([np.ptp(x) > 0.1 for x in rho[i].cpu().numpy()], device=DEV)
            essais.append((float(((r - r.mean(1, keepdim=True))[col] ** 2).mean().sqrt()) if col.any() else 0.0, float(f), S[j]))
        m = min(essais, key=lambda x: x[0])
        f_[c], s_[i], avant[c], apres[c] = m[1], m[2], essais[0][0], m[0]
    return f_, s_, avant, apres


def couples(d, vmax=50, lmax=65, n=2500, graine=0):
    th = torch.rad2deg(torch.acos(d[:, 2].clamp(-1, 1)))
    v, l = torch.nonzero(th < vmax)[:, 0], torch.nonzero(th < lmax)[:, 0]
    i = torch.cartesian_prod(v, l)
    i = i[i[:, 0] != i[:, 1]]  # la caméra cache sa propre lampe
    return i[torch.randperm(len(i), generator=torch.Generator().manual_seed(graine))[:n]]


def ecrire(sortie, noms, classes, q, rho, med, moy, plus=None):
    T = {}
    for i, n in enumerate(noms):
        T[n] = {"classe": classes[i], **{k: round(float(x), 4) for k, x in zip(NOMS, q[i])}, "rho": [round(float(x), 4) for x in rho[i]], "erreur": round(float(med[i]), 4), "erreur_moyenne": round(float(moy[i]), 4), **({k: v[i] for k, v in plus.items()} if plus else {})}
    sortie.write_text(json.dumps(T, indent=0))
    for c in sorted(set(classes)):
        x = [T[n] for n in noms if T[n]["classe"] == c]
        print(f"{c:12s} {len(x):3d} erreur {np.median([y['erreur'] for y in x]):.3f} | " + " ".join(f"{k} {np.quantile([y[k] for y in x], .25):.2f}/{np.median([y[k] for y in x]):.2f}/{np.quantile([y[k] for y in x], .75):.2f}" for k in NOMS), flush=True)


def btf(a):
    from labo.sim2.mesurees import lire, valeurs

    R, F = json.loads(a.rebonds.read_text()), {"fabric": 0.70, "leather": 0.70, "wood": 0.46, "stone": 0.34, "wallpaper": 0.58, "carpet": 0.68, "felt": 0.22}
    noms, Y = sorted(R), []
    for n in noms:
        m = lire(a.dossier / f"{n}.btf", DEV)
        d = torch.as_tensor(m.directions, dtype=torch.float32)
        i = couples(d)
        t = torch.randperm(len(m.V), generator=torch.Generator().manual_seed(1))[:600].to(DEV)
        dd, M = d.to(DEV), torch.zeros(len(i), 3, device=DEV)
        for v in i[:, 0].unique().tolist():
            k = torch.nonzero(i[:, 0] == v)[:, 0]
            M[k.to(DEV)] = valeurs(m, t, dd[v].expand(len(t), 3)).mean(0)[i[k, 1].to(DEV)]
        Y.append(M)
    classes = [n[:-2] for n in noms]
    C = torch.tensor([R[n]["finesses"]["1"] for n in noms], dtype=torch.float32, device=DEV)
    K = torch.tensor([np.mean(np.array(R[n]["finesses"]["1"]) / (1 - F[c] * np.array(R[n]["rho"]))) / 1.19 for n, c in zip(noms, classes)], dtype=torch.float32, device=DEV)
    for tour in range(3):  # le reflet, puis le relief et son effacement sachant ce reflet, et on recommence : un reflet blanc imite l'effacement, il ne faut pas le compter deux fois
        q, rho, med, moy = ajuster(torch.stack(Y), dd[i[:, 0]], dd[i[:, 1]], K, torch.tensor([F[c] for c in classes], device=DEV), torch.zeros(len(noms), dtype=torch.bool, device=DEV), tours=500 if tour < 2 else 900, departs=3 if tour < 2 else 6)
        F, K, avant, apres = force_et_effacement(q, rho, C, classes)
        print("tour", tour, {c: f"f {F[c]:.2f} écart entre canaux {avant[c]:.3f} -> {apres[c]:.3f}" for c in F}, flush=True)
    gros = [float(np.mean(R[n]["finesses"]["3"]) / np.mean(R[n]["finesses"]["1"])) for n in noms]  # ce qui reste du contraste à 0,27 mm
    ecrire(a.sortie, noms, classes, q, rho, med, moy, {"pente": [round(float(x) * 1.414, 3) for x in K], "pente_vue": [round(float(x) * 1.414 * g, 3) for x, g in zip(K, gros)], "effacement": [F[c] for c in classes]})


def merl(a):
    """Format MERL : 3 x 90 x 90 x 180 doubles, tranches en (theta_h, theta_d, phi_d)."""
    th, ph = np.meshgrid(np.radians(np.arange(3, 66, 9)), np.radians(np.arange(0, 360, 24)), indexing="ij")
    d = torch.as_tensor(np.stack([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)], -1).reshape(-1, 3), dtype=torch.float32)
    i = couples(d, n=3000)
    V, L = d[i[:, 0]], d[i[:, 1]]
    H = torch.nn.functional.normalize(V + L, dim=1)
    tH = torch.acos(H[:, 2].clamp(-1, 1))
    pH = torch.atan2(H[:, 1], H[:, 0])
    rz = lambda p, x: torch.stack([p.cos() * x[:, 0] - p.sin() * x[:, 1], p.sin() * x[:, 0] + p.cos() * x[:, 1], x[:, 2]], 1)
    ry = lambda p, x: torch.stack([p.cos() * x[:, 0] + p.sin() * x[:, 2], x[:, 1], -p.sin() * x[:, 0] + p.cos() * x[:, 2]], 1)
    D = ry(-tH, rz(-pH, L))
    tD, pD = torch.acos(D[:, 2].clamp(-1, 1)), torch.remainder(torch.atan2(D[:, 1], D[:, 0]), math.pi)
    a_, b_, c_ = ((tH / (math.pi / 2)).clamp(0, 1).sqrt() * 90).long().clamp(max=89), (tD / (math.pi / 2) * 90).long().clamp(0, 89), (pD / math.pi * 180).long().clamp(0, 179)
    k = (c_ + 180 * (b_ + 90 * a_)).numpy()
    noms, Y = [], []
    for f in sorted(a.dossier.rglob("*.binary")):
        x = np.fromfile(f, "<f8", offset=12)
        assert len(x) == 3 * 90 * 90 * 180, f
        y = np.stack([x[k + j * 90 * 90 * 180] * e for j, e in enumerate((1 / 1500, 1.15 / 1500, 1.66 / 1500))], 1)
        noms.append(f.stem), Y.append(torch.as_tensor(np.maximum(y, 0), dtype=torch.float32, device=DEV) * L[:, 2:].to(DEV))
    def classe(n):
        for c, m in (("metal", ("aluminium", "brass", "nickel", "steel", "chrome", "tungsten", "ss440", "hematite", "bronze", "silver-metallic", "gold-metallic", "copper")), ("caoutchouc", ("rubber", "latex")), ("tissu", ("fabric", "felt", "polyethylene-x", "velvet", "nylon")),
                     ("bois", ("maple", "oak", "walnut", "cherry", "pine", "fruitwood", "colonial", "natural-209", "ipswich", "special", "pickled")), ("mousse", ("foam", "sponge")), ("peinture", ("paint",)), ("pierre", ("marble", "aventurnine", "obsidian", "jasper", "pearl")),
                     ("plastique", ("plastic", "phenolic", "acrylic", "delrin", "teflon", "pvc", "polyurethane", "polyethylene", "neoprene", "specular", "diffuse"))):
            if any(x in n for x in m):
                return c
        return "autre"
    C = [classe(n) for n in noms]
    n = len(noms)
    q, rho, med, moy = ajuster(torch.stack(Y), V.to(DEV), L.to(DEV), torch.full((n,), 1e-3, device=DEV), torch.zeros(n, device=DEV), torch.tensor([c == "metal" for c in C], device=DEV))
    ecrire(a.sortie, noms, C, q, rho, med, moy)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    q = s.add_parser("btf")
    q.add_argument("dossier", type=Path), q.add_argument("rebonds", type=Path), q.add_argument("sortie", type=Path), q.set_defaults(faire=btf)
    q = s.add_parser("merl")
    q.add_argument("dossier", type=Path), q.add_argument("sortie", type=Path), q.set_defaults(faire=merl)
    a = p.parse_args()
    a.faire(a)
