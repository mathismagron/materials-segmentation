"""Banc d'essai du simulateur : une vraie cafetière refaite, cause par cause : python -m labo.sim2.replique <regles.json> <ancien.json> <sortie> [--versions A,B,...]

A : réglage d'E079. B : coeur clair et halo teinté. C : B et cartes par point, lues sur les poses et LED de réglage. D : B et états tirés au hasard (`etats.py`), sans rien lire de l'objet.
Le jugement porte sur les poses et LED de contrôle : erreur médiane, quantiles et contraste local, sous une seule LED."""

import argparse
import json
import math
import random
import time
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.calibration import echelle_rvb
from labo.sim2 import etats as E
from labo.sim2 import reel as RE
from labo.sim2 import traceur as T

ECH = torch.tensor(np.asarray(echelle_rvb(), np.float32), device="cuda")
EPS = 3.567e-5


def flouter(x, s):
    """Flou gaussien de [L, h, w], bords à zéro."""
    r = int(4 * s + 0.5)
    k = torch.exp(-0.5 * (torch.arange(-r, r + 1, device=x.device) / s) ** 2)
    k = (k / k.sum())[None, None]
    x = torch.nn.functional.conv1d(x.flatten(0, 1)[:, None], k, padding=r).view(x.shape)
    return torch.nn.functional.conv1d(x.transpose(1, 2).flatten(0, 1)[:, None], k, padding=r).view(x.shape[0], x.shape[2], x.shape[1]).transpose(1, 2)


def alleger(v, f, zone, pas=0.2):
    """Sommets regroupés par cubes de `pas` mm : quatre fois moins de faces, bien assez pour des pixels de 0,5 mm."""
    v, f = torch.as_tensor(v, device="cuda"), torch.as_tensor(f, device="cuda").long()
    g = torch.floor((v - v.min(0).values) / pas).long()
    _, inv = ((g[:, 0] * 100_003 + g[:, 1]) * 100_003 + g[:, 2]).unique(return_inverse=True)
    n = torch.bincount(inv).float()[:, None]
    w = torch.zeros(len(n), 3, device="cuda").index_add_(0, inv, v) / n
    f = inv[f]
    garde = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    return w.cpu().numpy(), f[garde].cpu().numpy(), zone[garde.cpu().numpy()]


def charger_leger(objet, charger=RE.charger):
    s, v, f, R, C, zone, *reste = charger(objet)
    v, f, zone = alleger(v, f, zone)
    torch.cuda.empty_cache()
    return s, v, f, R, C, zone, *reste


class Banc:
    def __init__(self):
        RE.charger = charger_leger
        self.x = x = RE.Reel("moka_pot", par_pose=400)
        self.s, self.sc = x.s, x.scene
        self.nf, self.e = len(x.geo["f"]), x.scene.etiquettes
        self.V, self.f = torch.as_tensor(x.geo["v"], device="cuda"), torch.as_tensor(x.geo["f"], device="cuda").long()
        self.n0 = torch.as_tensor(x.geo["n"], device="cuda").float()
        self.vues, self.n, self.lueur = {}, None, 0.0

    def vue(self, k):
        """Pixels du masque d'une pose et leurs mesures [n, L, 3], sans la couleur des LED."""
        if k not in self.vues:
            y, x = np.nonzero(self.s.masque(k))
            c = (y.min(), y.max() + 1, x.min(), x.max() + 1)
            im, brut = self.s.pile(k, c)
            pix = torch.as_tensor(np.stack([x, y], 1).astype(np.float32), device="cuda")
            I = torch.as_tensor(im[:, y - c[0], x - c[2]].transpose(1, 0, 2), device="cuda")
            self.vues[k] = dict(pix=pix, I=I, ok=torch.as_tensor(brut[:, y - c[0], x - c[2]].T < 0.9, device="cuda") & ~torch.as_tensor(self.s.exclues[k], device="cuda")[None],
                                y=torch.as_tensor(y - c[0], device="cuda"), x=torch.as_tensor(x - c[2], device="cuda"), forme=(c[1] - c[0], c[3] - c[2]), cadre=c, im=torch.as_tensor(im, device="cuda"))
        return self.vues[k]

    def rendre(self, k, spp=64, graine=0, pix=None, **o):
        p = self.vue(k)["pix"] if pix is None else pix
        x, s = self.x, self.s
        return T.tracer(self.sc, x.R, x.C, s.f, (s.cx, s.cy), x.Lp, x.La, s.leds["mu"], s.leds["I0"] * RE.GAIN, p, torch.full((len(p),), k, device="cuda"), spp=spp, graine=graine, **o)[0]

    def poser(self, zones, table, support, lueur=None, halo=None, base=None, niveau=None, normales=None, tuiles=None, uv=None):
        """`zones` : [K, 8] base RVB, r1, F0 RVB, r2. `halo`, `base`, `niveau` : logarithmes par face ou par coin."""
        if self.x.support != support:
            self.x.construire(support)
            self.sc = self.x.scene
        self.sc.lueur = self.lueur if lueur is None else lueur
        c = self.sc.coins_t
        c[: self.nf, :, 8:12] = 0
        c[: self.nf, :, :8] = torch.as_tensor(zones, dtype=torch.float32, device="cuda")[self.e][:, None]
        co = lambda v: v.view(self.nf, -1, 1) if v.dim() == 1 and len(v) == self.nf else v.view(self.nf, 3, 1)
        if base is not None:
            c[: self.nf, :, 0:3] = (c[: self.nf, :, 0:3] * torch.exp(co(base))).clamp(0, 0.95)
        if niveau is not None:
            c[: self.nf, :, 4:7] = (c[: self.nf, :, 4:7] * torch.exp(co(niveau))).clamp(0.005, 0.98)
        if halo is not None:
            c[: self.nf, :, 11:12] = co(halo)
        t = torch.zeros(len(table) + 1, T.N_MAT, device="cuda")
        for i, m in enumerate(table):
            for a, v in ({"sheen_r": 0.4, "vernis_r": 0.06} | m).items():
                t[i, T.SUR[a]] = float(v)
        t[len(table), T.SUR["lambert"]] = 1
        if tuiles:
            c[: self.nf, :, 8:10] = uv
            c[: self.nf, :, 10] = 1
            gros, d = [], 0
            for i, q, cote in tuiles:
                t[i, T.SUR["tB"]], t[i, T.SUR["nB"]], t[i, T.SUR["cB"]] = d, q.shape[0], 1 / cote
                gros.append(torch.as_tensor(q, device="cuda").half().reshape(-1)), (d := d + q.shape[0] ** 2)
            self.sc.tuiles = T.dr.cuda.ad.Float16(torch.cat(gros))
        self.sc.coins = None
        self.sc.coins, self.sc.table = T.tampon(c), T.tampon(t)
        self.sc.N = T.tampon(torch.cat([self.n0 if normales is None else normales, torch.zeros(1, 3, device="cuda") + torch.tensor([0, 0, 1.0], device="cuda")]).float()
                             if not support else torch.cat([self.n0 if normales is None else normales, torch.tensor([[0, 0, 1.0]], device="cuda").expand(96, 3)]))

    def onduler(self, sn, graine=0):
        """Normales ondulées : `sn` [K] degrés par zone, ondes de 6 à 45 mm. La surface scannée, lissée, est plus plate que la vraie."""
        h = np.random.default_rng(graine)
        d = torch.zeros_like(self.n0)
        for lo, hi in ((6, 12), (12, 25), (25, 45)):
            w = h.normal(size=(10, 3))
            w = torch.as_tensor(w / np.linalg.norm(w, axis=1, keepdims=True) * 2 * math.pi / h.uniform(lo, hi, (10, 1)), dtype=torch.float32, device="cuda")
            ph, a = torch.as_tensor(h.uniform(0, 6.28, 10), dtype=torch.float32, device="cuda"), torch.as_tensor(h.normal(size=(10, 3)), dtype=torch.float32, device="cuda")
            d += torch.cos(self.V @ w.T + ph) @ a
        d = d / d.std()
        z = torch.zeros(len(self.V), device="cuda").index_reduce_(0, self.f[:, 0], torch.as_tensor(np.tan(np.radians(sn)), dtype=torch.float32, device="cuda")[self.e], "amax")
        n = self.n0 + (d - (d * self.n0).sum(1, keepdim=True) * self.n0) * z[:, None]
        return n / n.norm(dim=1, keepdim=True)


def notes(v, S, leds):
    """Erreur médiane, puis rapports au réel : quantiles 90, 99 et 99,9, contraste local à 1, 2, 4 et 8 px. Médiane sur les LED."""
    m = torch.zeros(v["forme"], device="cuda")
    m[v["y"], v["x"]] = 1

    def stats(X):
        g = (X.clamp(max=1) / ECH).mean(-1).T
        im = torch.zeros(len(g), *v["forme"], device="cuda")
        im[:, v["y"], v["x"]] = g
        r = [torch.quantile(g, q, 1) for q in (0.9, 0.99, 0.999)]
        for s in (1, 2, 4, 8):
            er = -torch.nn.functional.max_pool2d(-m[None, None], 4 * s + 1, 1, 2 * s)[0, 0] > 0.5
            r.append((flouter(im, s) - flouter(im, 2 * s)).abs()[:, er].mean(1) / g.mean(1))
        return torch.stack(r, 1)

    l = [i for i in leds if bool(v["ok"][:, i].any())]
    a, b = S[:, l], v["I"][:, l]
    e = torch.log(((a / ECH).mean(-1) + EPS) / ((b / ECH).mean(-1).clamp_min(0) + EPS)).abs()
    return float(e[v["ok"][:, l]].median()), (stats(a) / stats(b)).median(0).values.tolist(), e, l


def mesures(b, k, ech, spp=128):
    """Écart et biais dans les 119 mesures que lit le réseau, comme `reel.py` : l'unité est la distance entre deux matières."""
    from dataclasses import replace

    from affinite_contexte.descripteurs import depuis_cache, descripteurs
    from affinite_contexte.extraction import extraire

    x, s = b.x, b.s
    if not hasattr(b, "lots"):
        b.lots = {}
    if k not in b.lots:
        c = extraire(s, k, 8)
        vrai = RE.tourner(depuis_cache(c, None, "cuda"), x.Q, x.centre)
        b.lots[k] = c, vrai, descripteurs(vrai)[0]
    c, vrai, dv = b.lots[k]
    vt = torch.as_tensor([int(q) for q in c["vues"]], device="cuda")
    y0, x0 = c["origine"]
    pix = torch.as_tensor(np.stack([c["px"][:, 1] + x0, c["px"][:, 0] + y0], 1).astype(np.float32), device="cuda")
    lire = lambda pix, vue, **o: T.tracer(b.sc, x.R, x.C, s.f, (s.cx, s.cy), x.Lp, x.La, s.leds["mu"], s.leds["I0"] * RE.GAIN, pix, vue, spp=spp, **o)[0]
    Y = lire(pix, torch.full((len(pix),), k, device="cuda"))
    i, v = torch.nonzero(vrai.Ya.abs().sum((2, 3)) > 0, as_tuple=True)
    p = torch.einsum("nj,njk->nk", vrai.P[vrai.rep[i]] - vrai.C[v + 1], torch.as_tensor(x.R, dtype=torch.float32, device="cuda")[vt[v + 1]])
    Ya = torch.zeros_like(vrai.Ya)
    Ya[i, v] = lire(s.f * p[:, :2] / p[:, 2:] + torch.tensor([s.cx, s.cy], device="cuda"), vt[v + 1], graine=1, bilineaire=True, bloc=vrai.q)
    d = ((descripteurs(replace(vrai, Y=Y, Ya=Ya))[0] - dv) / torch.tensor(ech["echelle"], device="cuda")[: dv.shape[1]]).clamp(-10, 10)
    g = (vrai.grille // vrai.W // 8) * 10_000 + vrai.grille % vrai.W // 8
    _, i, n = g.unique(return_inverse=True, return_counts=True)
    m = torch.zeros(len(n), d.shape[1], device="cuda").index_add_(0, i, d) / n[:, None]
    return float((d**2).mean().sqrt()) / ech["separation"], float(((m**2).mean(1) * n).sum() / n.sum()) ** 0.5 / ech["separation"]


def details(b, v, k, S, leds, nom):
    """Par pièce : erreur médiane, écart signé médian et grain (écart relatif médian entre deux flous, à 1, 2 et 4 px) rapporté au réel. Ajouté après coup : le contraste moyen ne voit que les arêtes."""
    d = torch.cat([(v["pix"] - torch.tensor([b.s.cx, b.s.cy], device="cuda")) / b.s.f, torch.ones(len(v["pix"]), 1, device="cuda")], 1) @ torch.as_tensor(b.x.R[k], dtype=torch.float32, device="cuda").T
    f, _ = b.sc.maillage_objet.premier(torch.as_tensor(b.x.C[k], dtype=torch.float32, device="cuda").expand(len(d), 3), d / d.norm(dim=1, keepdim=True))
    z = torch.where(f >= 0, b.e[f.clamp_min(0)], -1)
    l = [i for i in leds if bool(v["ok"][:, i].any())]
    r = {}

    def grain(X, i):
        im, m = torch.zeros(len(l), *v["forme"], device="cuda"), torch.zeros(1, *v["forme"], device="cuda")
        im[:, v["y"][i], v["x"][i]], m[:, v["y"][i], v["x"][i]] = (X[i][:, l].clamp(max=1) / ECH).mean(-1).T, 1
        s_ = []
        for s in (1, 2, 4):
            a, c = flouter(im, s) / flouter(m, s).clamp_min(1e-3), flouter(im, 2 * s) / flouter(m, 2 * s).clamp_min(1e-3)
            er = (flouter(m, 2 * s)[0] > 0.9) & (m[0] > 0)
            s_.append(((a - c).abs() / c.clamp_min(1e-6))[:, er].median() if er.sum() > 50 else torch.tensor(float("nan"), device="cuda"))
        return torch.stack(s_)

    for a in range(9):
        i = torch.nonzero(z == a)[:, 0]
        if len(i) < 300:
            continue
        e = torch.log(((S[i][:, l] / ECH).mean(-1) + EPS) / ((v["I"][i][:, l] / ECH).mean(-1).clamp_min(0) + EPS))
        ok = v["ok"][i][:, l]
        r[b.x.noms[a]] = [float(e[ok].abs().median()), float(e[ok].median()), *(grain(S, i) / grain(v["I"], i)).tolist()]
    print("    ", nom, k, " ".join(f"{n[:12]} {q[0]:.2f}({q[1]:+.2f}) {q[2]:.2f}/{q[3]:.2f}/{q[4]:.2f} |" for n, q in r.items()), flush=True)
    return r


def lois(regles, x):
    """Coeur, halo et base de chaque zone, d'après `regles` (réglage sur distributions). Les petites zones gardent celles d'une voisine de même substance."""
    K = x.K
    Z, tab, sn = np.zeros((K, 8), np.float32), [], np.zeros(K)
    proche = {"logo": "bague", "charniere": "nervures", "bord_du_pied": "corps_du_bas", "interieur_du_bec": "couvercle", "tache_claire": "corps_du_bas", "rebord_sous_la_charniere": "poignee", "rainure_du_joint": "bague",
              "recoins_mal_vus": "couvercle", "axe_de_charniere": "nervures", "goupille": "nervures"}
    for i, n in enumerate(x.noms):
        q = regles.get(n) or regles.get(proche.get(n, ""))
        if q is None:  # soupape : laiton
            q = {"f0": [0.86, 0.68, 0.30], "r1": 0.13, "r2": 0.55, "w": 0.3, "base": 0.05, "n": 1.0, "sn": 1.5, "metal": True}
        f0 = np.array(q["f0"])
        Z[i] = [*(f0 * q["base"] if q["metal"] else [q["base"]] * 3), q["r1"], *f0, q["r2"]]
        tab.append({"metal": float(q["metal"]), "w2": q["w"], "fond": float(q["metal"]), "halo_n": q["n"], "sigma": 0.0})
        sn[i] = q["sn"]
    return Z, tab, sn


QS = (0.05, 0.25, 0.5, 0.75, 0.9, 0.97, 0.99, 0.997)


def regler(b, Z, tab, sn, support, poses, leds, essais=420, graine=0, points=0.35):
    """Recherche au hasard, toutes les zones à la fois. On compare, pièce par pièce et LED par LED, la distribution des intensités, pixels saturés compris, plus une part d'erreur point à point.

    Un écart point à point seul éteint les reflets : une normale fausse d'un degré déplace le pic, et un pic absent coûte alors moins qu'un pic à côté."""
    h, K = np.random.default_rng(graine), b.x.K
    metal = np.array([t["metal"] > 0.5 for t in tab])
    q = np.stack([np.log(Z[:, 3]), np.log(Z[:, 7]), np.log([t["w2"] for t in tab]), np.log(Z[:, 0:3].mean(1) + 1e-4), np.log(Z[:, 4:7].mean(1)), np.log(np.maximum(sn, 0.1)), np.array([t["halo_n"] for t in tab])], 1)
    bas = np.where(metal[:, None], np.log([0.04, 0.35, 0.02, 0.003, 0.75, 0.1, 1]), np.log([0.12, 0.3, 0.02, 0.001, 0.025, 0.1, 1]))
    haut = np.where(metal[:, None], np.log([0.2, 0.85, 0.7, 0.2, 0.95, 3.0, 1]), np.log([0.6, 0.9, 0.8, 0.1, 0.09, 3.0, 1]))
    haut[:, 6] = np.where(metal, 4.0, 0.0)  # exposant de la teinte, pas un logarithme
    q = np.clip(q, bas, haut)
    tf, tb = Z[:, 4:7] / Z[:, 4:7].mean(1, keepdims=True), Z[:, 0:3] / Z[:, 0:3].mean(1, keepdims=True)
    M = []
    for k in poses:
        v = b.vue(k)
        d = torch.cat([(v["pix"] - torch.tensor([b.s.cx, b.s.cy], device="cuda")) / b.s.f, torch.ones(len(v["pix"]), 1, device="cuda")], 1) @ torch.as_tensor(b.x.R[k], dtype=torch.float32, device="cuda").T
        f, _ = b.sc.maillage_objet.premier(torch.as_tensor(b.x.C[k], dtype=torch.float32, device="cuda").expand(len(d), 3), d / d.norm(dim=1, keepdim=True))
        z = torch.where(f >= 0, b.e[f.clamp_min(0)], -1)
        l = [i for i in leds if not b.s.exclues[k][i] and i != 24]
        for a in range(K):
            i = torch.nonzero(z == a)[:, 0]
            if len(i) >= 60:
                y = torch.log((v["I"][i][:, l].clamp(max=0.9) / ECH).mean(-1).clamp_min(0) + EPS)
                M.append((k, a, i, l, y, y.sort(0).values[(torch.tensor(QS, device="cuda") * (len(i) - 1)).long()], v["I"][i][:, l].amax(-1) < 0.85))

    def ecrire(q):
        e = np.exp(q)
        Y = np.zeros((K, 8), np.float32)
        Y[:, 0:3], Y[:, 3], Y[:, 4:7], Y[:, 7] = e[:, 3:4] * tb, e[:, 0], np.clip(e[:, 4:5] * tf, 0.01, 0.98), np.maximum(e[:, 1], e[:, 0])
        return Y, [t | {"w2": float(w), "halo_n": float(n)} for t, w, n in zip(tab, e[:, 2], q[:, 6])], e[:, 5]

    def cout(q, spp, g):
        Y, tt, s = ecrire(q)
        b.poser(Y, tt, support, normales=b.onduler(s))
        S = {k: b.rendre(k, spp, graine=g) * ECH for k in poses}
        c, n, notes_ = np.zeros(K), np.full(K, 1e-9), []
        for k, a, i, l, y, yq, clair in M:
            x = torch.log((S[k][i][:, l].clamp(max=0.9) / ECH).mean(-1) + EPS)
            r = (x.sort(0).values[(torch.tensor(QS, device="cuda") * (len(i) - 1)).long()] - yq).abs().clamp(max=2).mean() + points * (x - y).abs().clamp(max=1.5).mean()
            teinte = lambda X: (lambda s: (s[:, [0, 2]] / s[:, 1:2].clamp_min(1e-9)).clamp_min(1e-3).log())((X[i][:, l] / ECH * clair[..., None]).sum(0))
            r = r + 0.7 * (teinte(S[k]) - teinte(b.vue(k)["I"])).abs().mean()  # couleur de la pièce sous chaque LED
            notes_.append(r)
        for (_, a, i, *_), r in zip(M, torch.stack(notes_).tolist()):  # un seul aller-retour vers le processeur
            c[a] += r * len(i)
            n[a] += len(i)
        return np.where(n > 1, c / n, 0)

    note, larg = np.full(K, np.inf), 0.35
    for it in range(essais):
        if it in (essais // 2, 4 * essais // 5):
            note[:] = np.inf  # les voisines ont changé : on renote
        neuf = np.isinf(note).any()
        c = cout(p := q if neuf else np.clip(q + h.normal(size=q.shape) * (haut - bas) * larg * (h.random(q.shape) < 0.4), bas, haut), 24, 1)
        mieux = c < note
        q, note = np.where(mieux[:, None], p, q), np.where(mieux, c, note)
        if it % 30 == 29:
            larg = max(0.03, larg * 0.82)
    Y, tt, s = ecrire(q)
    for k in range(K):
        print(f"   {b.x.noms[k]:22s} coût {note[k]:.3f} F0 {Y[k, 4:7].mean():.2f} coeur {Y[k, 3]:.3f} halo {Y[k, 7]:.2f} poids {tt[k]['w2']:.3f} base {Y[k, :3].mean():.4f} onde {s[k]:.2f} teinte {tt[k]['halo_n']:.1f}", flush=True)
    return Y, tt, s


def cartes(b, poser, poses, leds, cote=0.6, tours=3, rappel=4.0, garde=None):
    """Résidu réel sur simulé par petit cube de surface, lu sur les poses et LED de réglage, loin du coeur du reflet : la matière y domine, une normale fausse y compte peu.

    Rend le logarithme du facteur commun au halo et à la base, par face. `poser(g)` écrit la scène avec ces facteurs. `rappel` : poids, en nombre de mesures, du retour vers zéro."""
    c = b.V[b.f].mean(1)
    g = torch.floor((c - c.min(0).values) / cote).long()
    _, inv = (((g[:, 0] * 100_003 + g[:, 1]) * 100_003 + g[:, 2]) * 32 + b.e).unique(return_inverse=True)
    M = int(inv.max()) + 1
    n = torch.bincount(inv, minlength=M).float()[:, None]
    moy = lambda v: torch.zeros(M, v.shape[1], device="cuda").index_add_(0, inv, v) / n
    P, N = moy(c), torch.nn.functional.normalize(moy(b.n0[b.f].mean(1)), dim=1)
    x, s, vues = b.x, b.s, []
    z = torch.zeros(M, dtype=torch.long, device="cuda").scatter_(0, inv, b.e)
    for k in poses:
        v = b.vue(k)
        R, C = (torch.as_tensor(q[k], dtype=torch.float32, device="cuda") for q in (x.R, x.C))
        p = (P - C) @ R
        uv = s.f * p[:, :2] / p[:, 2:] + torch.tensor([s.cx, s.cy], device="cuda")
        D = C - P
        r = D.norm(dim=1)
        D = D / r[:, None]
        i = torch.nonzero(((N * D).sum(1) > 0.2) & ~b.sc.maillage_objet.occulte(P + 0.15 * N, D, r * 0.99))[:, 0]
        l = [j for j in leds if not s.exclues[k][j] and j != 24]
        h, w = v["forme"]
        gr = torch.stack([(uv[i, 0] - v["cadre"][2]) / (w - 1), (uv[i, 1] - v["cadre"][0]) / (h - 1)], 1) * 2 - 1
        Y = torch.nn.functional.grid_sample(v["im"][l].permute(0, 3, 1, 2).float(), gr[None, None].expand(len(l), 1, -1, 2), align_corners=True)[:, :, 0].permute(2, 0, 1)
        L = torch.nn.functional.normalize(torch.as_tensor(x.Lp[k, l], dtype=torch.float32, device="cuda")[None] - P[i][:, None], dim=2)
        H = torch.nn.functional.normalize(L + D[i][:, None], dim=2)
        ok = ((L * N[i][:, None]).sum(2) > 0.1) & ((H * N[i][:, None]).sum(2) < math.cos(math.radians(9))) & (Y.amax(2) < 0.85)
        vues.append((k, i, uv[i], l, torch.log((Y / ECH).mean(2).clamp_min(0) + EPS), ok.float()))
    G = torch.zeros(M, device="cuda")
    for t in range(tours):
        poser(G[inv])
        a, w, A, W = torch.zeros(M, device="cuda"), torch.zeros(M, device="cuda"), [], []
        for k, i, uv, l, y, ok in vues:
            S = torch.log(b.rendre(k, 48, pix=uv, graine=t)[:, l].mean(2) + EPS)
            A.append(torch.zeros(M, device="cuda").index_add_(0, i, ((y - S).clamp(-2, 2) * ok).sum(1))), W.append(torch.zeros(M, device="cuda").index_add_(0, i, ok.sum(1)))
        a, w = sum(A), sum(W)
        if t == 0:  # ce que la carte des autres poses prédit d'une pose : une part par pièce, de 0 à 1
            haut, bas = torch.zeros(b.x.K, device="cuda"), torch.full((b.x.K,), 1e-6, device="cuda")
            for ak, wk in zip(A, W):
                g_ = (a - ak) / (w - wk + rappel)
                haut.index_add_(0, z, ak * g_), bas.index_add_(0, z, wk * g_**2)
            part = (haut / bas).clamp(0, 1)
        G = (part[z] * (G * w + a) / (w + rappel)).clamp(-2.5, 2.5)
    print("cubes", M, "sans mesure", round(float((w < 4).float().mean()), 3), "| part gardée", part[:9].cpu().numpy().round(2), "| ln facteur par pièce, moyenne et écart-type", [(x.noms[k][:12], round(float(G[(z == k) & (w >= 4)].mean()), 2), round(float(G[(z == k) & (w >= 4)].std()), 2)) for k in range(9)], flush=True)
    if garde:
        torch.save({"G": G.cpu(), "P": P.cpu(), "z": z.cpu(), "w": w.cpu(), "N": N.cpu()}, garde)
    return G[inv]


def au_hasard(b, Z, tab, sn, graine):
    """Des états tirés au hasard sur la loi de chaque zone : rien n'est lu sur l'objet."""
    alea, h = random.Random(graine), np.random.default_rng(graine)
    coin = b.f.reshape(-1)
    P, N = b.V[coin].cpu().numpy(), b.n0[coin].cpu().numpy()
    z = b.e.repeat_interleave(3).cpu().numpy()
    halo, tuiles = np.zeros(len(P), np.float32), []
    for k, t in enumerate(tab):
        i = np.nonzero(z == k)[0]
        if len(i) < 3000:
            continue
        for d in range(0, len(i), 3_000_000):  # le tirage est refait à l'identique pour chaque morceau
            j = i[d:d + 3_000_000]
            halo[j] = E.lent(random.Random(graine * 100 + k), np.random.default_rng(graine * 100 + k), P[j], N[j], None, 150.0)["halo"]
        _, nom, g = E.etat(alea, "metal" if t["metal"] else "plastique")
        from labo.sim2.banque import paquet

        q = E.fabriquer(nom, g)
        tuiles.append((k, paquet(q), q.cote))
        print("  ", b.x.noms[k], nom, flush=True)
    nf = b.n0[b.f].mean(1).abs()
    c = b.V[b.f]
    dessus, cote = nf[:, 2] > 0.75, nf[:, 0] > nf[:, 1]
    u = torch.where(dessus[:, None] | ~cote[:, None], c[..., 0], c[..., 1])
    v = torch.where(dessus[:, None], c[..., 1], c[..., 2])
    return torch.as_tensor(halo, device="cuda"), tuiles, torch.stack([u, v], -1)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("regles", type=Path)
    p.add_argument("ancien", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--versions", default="A,B,C,D")
    p.add_argument("--dev", action="store_true", help="réglage sur les poses 0, 40, 66 et une LED sur quatre, jugement sur la pose 20 et les autres LED paires")
    p.add_argument("--spp", type=int, default=64)
    p.add_argument("--support", type=float, default=0.0135)
    p.add_argument("--echelle", type=Path, help="échelle des mesures (`comparer.py`), pour l'écart dans les 119 canaux")
    p.add_argument("--lueur", type=float, default=4e-4, help="part de l'éclairement renvoyée par la pièce, lue sur les zones sombres du couvercle, poses et LED de réglage")
    p.add_argument("--essais", type=int, default=0)
    p.add_argument("--points", type=float, default=0.35)
    p.add_argument("--flou", type=float, default=T.FLOU_BRILLANT)
    a = p.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    b = Banc()
    poses = ((0, 40, 66), (20,)) if a.dev else RE.POSES["moka_pot"]
    leds = (range(0, 30, 4), range(2, 30, 4)) if a.dev else (range(0, 30, 2), range(1, 30, 2))
    torch.cuda.empty_cache()
    print("chargé", round(time.time() - t0), "s", b.nf, "faces", flush=True)
    anc = json.loads(a.ancien.read_text(encoding="utf-8"))["bilans"]["complet"]
    Z, tab, sn = lois(json.loads(a.regles.read_text(encoding="utf-8")), b.x)
    b.n, T.FLOU_BRILLANT, R = b.n0, a.flou, {}
    D, Me = {}, {}
    b.lueur = a.lueur
    loi = a.sortie / "loi.npz"
    if loi.exists() and not a.essais:  # la loi déjà réglée
        with np.load(loi) as q:
            Z, sn, tab = q["Z"], q["sn"], [t | {"w2": float(w), "halo_n": float(n)} for t, w, n in zip(tab, q["w2"], q["n"])]
    if a.essais:
        t = time.time()
        Z, tab, sn = regler(b, Z, tab, sn, a.support, poses[0], leds[0], a.essais, points=a.points)
        print("réglé en", round(time.time() - t), "s", flush=True)
        np.savez(a.sortie / "loi.npz", Z=Z, sn=sn, w2=[t["w2"] for t in tab], n=[t["halo_n"] for t in tab], metal=[t["metal"] for t in tab])
    for nom in a.versions.split(","):
        t = time.time()
        T.ROULETTE = 1.0 if nom == "A" else 20.0
        if nom == "A":
            q, coul = np.array(anc[1]), np.array(anc[2])
            m = b.x.metal
            f0, r = np.exp(q[:, 1]), np.exp(q[:, 2])
            Q = np.zeros((b.x.K, 8), np.float32)
            Q[:, 0:3] = np.where(m[:, None], (f0 * q[:, 6])[:, None], np.exp(q[:, 0])[:, None]) * coul
            Q[:, 3], Q[:, 4:7], Q[:, 7] = r, np.where(m[:, None], np.clip(f0[:, None] * coul, 0.02, 0.98), f0[:, None]), np.clip(r * np.exp(q[:, 4]), 0.03, 1)
            b.poser(Q, [{"metal": float(m[i]), "w2": q[i, 3], "sigma": q[i, 5], "fond": float(m[i])} for i in range(b.x.K)], 0.03, lueur=0.0)
        else:
            normales = b.onduler(sn)
            if nom[0] == "B":
                b.poser(Z, tab, a.support, normales=normales)
            elif nom[0] == "C":
                w = torch.tensor([t_["w2"] for t_ in tab], dtype=torch.float32, device="cuda")[b.e]

                def ecrire(g):  # le poids monte de `g` : le halo se compte rapporté au coeur
                    u = (w * torch.exp(g)).clamp(max=0.95)
                    b.poser(Z, tab, a.support, halo=torch.log(u / (1 - u)) - torch.log(w / (1 - w)), base=g, normales=normales)

                ecrire(cartes(b, ecrire, poses[0], leds[0], garde=a.sortie / "carte.pt"))
            else:
                halo, tuiles, uv = au_hasard(b, Z, tab, sn, int(nom[1:] or 0))
                b.poser(Z, tab, a.support, halo=halo, normales=normales, tuiles=tuiles, uv=uv)
        L = []
        for k in poses[1]:
            t1 = time.time()
            S = b.rendre(k, a.spp) * ECH
            dt = time.time() - t1
            S2 = b.rendre(k, a.spp, graine=5) * ECH
            v = b.vue(k)
            u, w = S.mean((1, 2)), S2.mean((1, 2))
            points = float((((u - w).abs() / (u + w + 1e-6)) > 0.25).float().mean())
            S = (S + S2) / 2
            err, st, e, l = notes(v, S, leds[1])
            L.append([err, *st])
            print(f"{nom} pose {k} erreur {err:.3f} | q90 q99 q99.9", np.round(st[:3], 2), "contraste", np.round(st[3:], 2), f"| points parasites {100 * points:.2f} % | {dt:.1f} s", flush=True)
            if a.echelle:
                m = mesures(b, k, json.loads(a.echelle.read_text()))
                Me.setdefault(nom, []).append(m)
                print(f"     {nom} {k} mesures : écart {m[0]:.3f} biais {m[1]:.3f}", flush=True)
            D.setdefault(nom, []).append(details(b, v, k, S, leds[1], nom))
            torch.save({"S": S.half().cpu(), "pix": v["pix"].cpu(), "cadre": v["cadre"]}, a.sortie / f"{nom}_p{k:02d}.pt")
        R[nom] = L
        print(nom, "moyenne", np.mean(L, 0).round(3), round(time.time() - t), "s", flush=True)
    f = a.sortie / f"notes{'_dev' if a.dev else ''}.json"
    f.write_text(json.dumps((json.loads(f.read_text()) if f.exists() else {}) | R))
    f.with_name(f.name.replace("notes", "pieces")).write_text(json.dumps(D))
    if Me:
        f.with_name("mesures.json").write_text(json.dumps(Me))
