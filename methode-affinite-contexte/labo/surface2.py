"""E085 : une seule carte de matières par objet, sur sa surface, à partir de nombreuses poses de référence.

python -m labo.surface2 <rasters> <sortie> --poids n.pt[,n2.pt] [--approches vue,a1,a3,...] [--objets debut,debut] [--agregateur a5.pt]

`rasters` : dossier de `labo.refs` (`<objet>_p<pose>_v<n>__0.pt`) ou de scènes simulées (`<n>_<ref>.pt`). Une approche est une fonction qui rend la
log-cote de chaque paire de points de la surface. La partition et le report dans les poses sont les mêmes pour toutes.
Écrit `<sortie>/<approche>/<cas>.npz` au format de `labo.gpu` (report par vote des régions de la pose), `<approche>_proche/` (chaque cellule prend la
matière du point le plus proche), et `<sortie>/<approche>/<objet>_surface.npz` (points, normales, matière à chaque décalage). Aucune vérité n'est lue.
"""

import argparse
import multiprocessing
import os
import re
import signal
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
from scipy.spatial import cKDTree
from torch import nn

os.environ.setdefault("W", "runs"), os.environ.setdefault("M", "runs")  # `labo.pyramide` les demande à l'import, sans rien y lire ici

from affinite_contexte.fusion import completer
from affinite_contexte.partition import BORNE, appuis_min, nettoyer
from labo.apprendre import bloc, cadres_de, entier
from labo.face import charger as charger_faces
from labo.gpu import NIVEAUX, REGIONS, charger, decider, lire_cadres
from labo.multi import tourner_cadre
from labo.pyramide import appuis, aux_appuis, deux_matrices, lectures, par_niveau
from labo.version import rattacher

DECALAGES = (-1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0, 3.0)
POINTS = 3000
RASANT = 0.05
N_INFO = 10
PERMS = [(0, 1, 2), (1, 2, 0), (2, 0, 1), (0, 2, 1), (2, 1, 0), (1, 0, 2)]


# ------------------------------------------------------------------------------------------------ objets et points

def objets_de(dossier, debuts=None):
    """{objet: [(cas, fichier)]}. Une pose de référence par cas."""
    s = {}
    for f in sorted(Path(dossier).glob("*.pt")):
        if m := re.fullmatch(r"(.+?)_p\d+_v\d+__0", f.stem):
            s.setdefault(m[1], []).append((f.stem[:-3], f))
        elif m := re.fullmatch(r"(\d+)_\d+", f.stem):
            s.setdefault(m[1], []).append((f.stem, f))
    return {o: v for o, v in s.items() if not debuts or any(o.startswith(d) for d in debuts)}


def informations(x):
    """Ce qu'une pose voit de chaque cellule [n, N_INFO], lu dans les canaux du raster [N_ENTREE, n] (`descripteurs`).

    Inclinaison, couples vue-LED proches puis très proches du miroir, étendue des angles, couples en tout, LED utiles de la référence (le reste
    est à l'ombre ou saturé), cavité, nombre de vues utiles, confiance et résidu de la stéréophotométrie."""
    x = x.float()
    t, ref = torch.expm1(x[60:73]), torch.expm1(x[86:99])
    return torch.stack([x[110].clamp(0, 1), torch.log1p(t[:6].sum(0)) / 3, torch.log1p(t[:3].sum(0)) / 3, (t > 0.5).float().mean(0),
                        torch.log1p(t.sum(0)) / 5, torch.log1p(ref.sum(0)) / 3, x[0], x[109] / 2, x[104], x[103] / 3], 1)


def arbres_de(P, N):
    """Arbre des cellules de chaque pose qui touchent le maillage, et leurs numéros. Les autres ont toutes le point (0, 0, 0) : des milliers de
    doublons rendraient la recherche linéaire."""
    ici = [np.flatnonzero((n * n).sum(1) > 0.25) for n in N]
    return [(cKDTree(p[i]), i) for p, i in zip(P, ici)]


def correspondre(arbres, N, pool_P, pool_N, pas):
    """Pour chaque point, la cellule de chaque pose qui le montre, ou -1. [L, K]"""
    idx = np.full((len(pool_P), len(N)), -1)
    for j, ((arbre, ici), n, h) in enumerate(zip(arbres, N, pas)):
        d, i = arbre.query(pool_P, distance_upper_bound=2.5 * h)
        i = ici[np.minimum(i, len(ici) - 1)]
        idx[:, j] = np.where(np.isfinite(d) & ((pool_N * n[i]).sum(1) > 0.7), i, -1)
    return idx


def tirer_points(P, N, cos, points=POINTS, graine=0):
    """Points tirés sur la surface. Un point vu par m poses compte m fois moins dans chacune. Rend pose d'origine, cellule et correspondances."""
    h, K = np.random.default_rng(graine), len(P)
    arbres = arbres_de(P, N)
    pas = [float(np.median(a.query(a.data[:: max(1, a.n // 3000)], k=2)[0][:, 1])) for a, _ in arbres]
    pose, cel = [], []
    for k in range(K):
        candidats = np.flatnonzero((cos[k] > 0.2) & ((N[k] * N[k]).sum(1) > 0.25))
        candidats = h.choice(candidats, min(len(candidats), 5000), replace=False)  # la multiplicité ne se calcule que sur eux
        w = 1 / np.maximum((correspondre(arbres, N, P[k][candidats], N[k][candidats], pas) >= 0).sum(1), 1)
        n = min(points // K, len(candidats))
        cel += list(h.choice(candidats, n, replace=False, p=w / w.sum()))
        pose += [k] * n
    pose, cel = np.array(pose), np.array(cel)
    pP, pN = (np.stack([V[k][c] for k, c in zip(pose, cel)]) for V in (P, N))
    idx = correspondre(arbres, N, pP, pN, pas)
    idx[np.arange(len(pose)), pose] = cel
    return pose, cel, pP, pN, idx, pas


class Objet:
    """Les poses d'un objet, ses points de surface et ce que chaque réseau y lit."""

    def __init__(self, cas, fichiers, dev, points=POINTS, faces=None):
        self.cas, self.dev = cas, dev
        ds = charger_faces(fichiers, faces) if faces else [torch.load(f, weights_only=False) for f in fichiers]
        self.place = [d.get("place", {}) for d in ds]
        for d in ds:  # les étiquettes des scènes simulées ne servent qu'à la note
            d["e"] = torch.full((len(d["P"]),), -1)
        self.cs = cadres_de(ds, dev)
        self.P, self.N = ([d[c].float().numpy() for d in ds] for c in ("P", "N"))
        self.info = [informations(d["x"]).numpy() for d in ds]
        self.pose, self.cel, self.pP, self.pN, self.idx, self.pas = tirer_points(self.P, self.N, [i[:, 0] for i in self.info], points)
        self.K, self.L = len(cas), len(self.pose)
        self.vu = torch.as_tensor(self.idx >= 0, device=dev)  # [L, K]
        self.infos = torch.zeros(self.L, self.K, N_INFO, device=dev)
        for j in range(self.K):
            v = np.flatnonzero(self.idx[:, j] >= 0)
            self.infos[v, j] = torch.as_tensor(self.info[j][self.idx[v, j]], device=dev)
        r = np.quantile(np.linalg.norm(self.pP - self.pP.mean(0), axis=1), 0.9)
        self.geo = torch.as_tensor(np.c_[(self.pP - self.pP.mean(0)) / r, self.pN], dtype=torch.float32, device=dev)
        self.sv, self.joint, self.lues = None, {}, {}


def genre_de(res):
    """Un réseau à cadres se lit en `cadres`, un réseau ordinaire comme t13 en `e045`."""
    return "cadres" if "globales" in getattr(res, "config", {}) else "e045"


def lire_une(o, res, j, essais):
    """La lecture d'une pose par un réseau, gardée sur le processeur : plusieurs ensembles s'en servent."""
    if (id(res), j) not in o.lues:
        lu = lire_cadres(res, [o.cs[j]], essais) if genre_de(res) == "cadres" else lectures(res, o.cs[j].r, 0, NIVEAUX["e045"])
        o.lues[id(res), j] = [(n, c, z.half().cpu(), b) for n, c, z, b in lu]
    return [(n, c, z.to(o.dev).float(), b) for n, c, z, b in o.lues[id(res), j]]


def cotes_points(o, j, ls):
    """Log-cotes que la pose `j` donne aux paires de points qu'elle voit, lecture entière seule : les tuiles gravent leurs erreurs dans le consensus."""
    v = np.flatnonzero(o.idx[:, j] >= 0)
    cel = torch.as_tensor(o.idx[v, j], device=o.dev)
    somme, compte = 0, 0
    for _, _, z, biais in [x for x in ls if x[0] == "entier"]:
        for zt, b in zip(z[:, cel], biais):
            somme = somme + (b - torch.cdist(zt, zt).pow(2)).clamp(-BORNE, BORNE)
            compte += 1
    v = torch.as_tensor(v, device=o.dev)
    o.sv[j][v[:, None], v] = (somme / compte).half()


def lire_vues(o, reseaux, essais, ex, decalages=DECALAGES):
    """Chaque pose seule : sa carte et ses régions, comme `labo.gpu --lecture cadres`, et la log-cote qu'elle donne à chaque paire de points.

    Sans `ex`, seules les log-cotes sont calculées."""
    attente, o.sv = [], torch.zeros(o.K, o.L, o.L, dtype=torch.float16, device=o.dev)
    o.vues = []
    genre = genre_de(reseaux[0])
    for j, c in enumerate(o.cs):
        ls = [x for res in reseaux for x in lire_une(o, res, j, essais)]
        m = (c.r.masque > 0).cpu().numpy()
        n, f = int(m.sum()), bloc(c)
        ia = appuis(n)
        la = aux_appuis(ls, ia)
        niv = {k: (x.half().cpu().numpy().astype(np.float32), y.cpu().numpy().astype(np.float32)) for k, (x, y) in par_niveau(la, len(ia)).items()}
        if ex:
            attente.append((j, ex.submit(decider, genre, niv, np.argwhere(m)[ia], m, f, appuis_min(len(ia), n), list(decalages)), ls, la, ia, n, m))
        cotes_points(o, j, ls)
    for j, futur, ls, la, ia, n, m in attente:
        e, groupes, _ = futur.result()
        r = rattacher(ls, la, n, e, REGIONS[genre])
        o.vues.append({"ia": ia, "regions": r, "reg_appuis": np.asarray(e), "cartes": np.stack([nettoyer(g[r], m) for g in groupes]), "n": n, "m": m})


@torch.no_grad()
def lire_joint(res, cs, essais, voulues, seules=False):
    """Tous les cadres de `cs`, objet entier, dans un seul passage comme une seule scène. Rend `z` [essais, cellules voulues, D] par cadre, et les biais.

    `seules` : un seul passage aussi, mais chaque cadre est sa propre scène, donc lu comme s'il était seul."""
    dev = cs[0].geo.device
    cadres = [entier(c) for c in cs]
    places = [torch.nonzero(c.r.masque > 0)[i] // bloc(c) for c, i in zip(cs, voulues)]
    sorties, biais = [[] for _ in cs], []
    for t in range(essais):
        k = (t * 3) % 8
        g = torch.Generator(dev).manual_seed(t)
        Q = torch.linalg.qr(torch.randn(3, 3, generator=g, device=dev))[0]
        tr = []
        for c in cadres:
            d = tourner_cadre(c, k, PERMS[t % 6], res.config.get("teinte", False))
            geo = d.geo.clone()
            geo[:3], geo[3:6] = torch.einsum("ij,jhw->ihw", Q, d.geo[:3]), torch.einsum("ij,jhw->ihw", Q, d.geo[3:6])
            d.geo = geo
            tr.append(d)
        with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
            z = res(tr, list(range(len(tr))) if seules else [0] * len(tr))[0]
        z = z.float()
        for j, p in enumerate(places):
            h, w = tr[j].r.masque.shape
            v = z[j][:, :h, :w]
            v = v.transpose(-1, -2) if k & 4 else v
            v = v.flip(-2) if k & 2 else v
            v = v.flip(-1) if k & 1 else v
            sorties[j].append(v[:, p[:, 0], p[:, 1]].T)
        biais.append(float(res.biais))
    return [torch.stack(s) for s in sorties], biais


def aux_points(o, res, essais, paquet, seules=False):
    """z [poses du paquet, essais, L, D], nul où la pose ne voit pas le point, et les biais."""
    vis = [np.flatnonzero(o.idx[:, j] >= 0) for j in paquet]
    zs, biais = lire_joint(res, [o.cs[j] for j in paquet], essais, [torch.as_tensor(o.idx[v, j], device=o.dev) for v, j in zip(vis, paquet)], seules)
    z = torch.zeros(len(paquet), essais, o.L, zs[0].shape[-1], device=o.dev)
    for a, v in enumerate(vis):
        z[a][:, v] = zs[a]
    return z, biais


def lire_paquet(o, reseaux, essais, paquet):
    """`aux_points` par réseau, gardé pour les approches qui repassent sur le même paquet."""
    for res in reseaux:
        if (id(res), tuple(paquet), essais) not in o.joint:
            o.joint[id(res), tuple(paquet), essais] = aux_points(o, res, essais, paquet)
    return [o.joint[id(res), tuple(paquet), essais] for res in reseaux]


def cotes_seules(o, reseaux, essais, paquet=12):
    """`o.sv` sans les cartes de chaque pose : les poses passent par lots, chacune seule. Pour apprendre A5, bien plus vite que `lire_vues`."""
    somme = torch.zeros(o.K, o.L, o.L, device=o.dev)
    for res in reseaux:
        for d in range(0, o.K, paquet):
            z, biais = aux_points(o, res, essais, list(range(d, min(d + paquet, o.K))), seules=True)
            for a in range(len(z)):
                for zt, b in zip(z[a], biais):
                    somme[d + a] += (b - torch.cdist(zt, zt).pow(2)).clamp(-BORNE, BORNE)
    vu = o.vu.T.float()
    o.sv = (somme / (essais * len(reseaux)) * vu[:, :, None] * vu[:, None]).half()


def paquets(recouvrement, taille):
    """Paquets de `taille` poses qui se recouvrent : une chaîne de proche en proche, coupée en fenêtres qui avancent de moitié."""
    K = len(recouvrement)
    if taille >= K:
        return [list(range(K))]
    ordre = [0]
    while len(ordre) < K:
        reste = [j for j in range(K) if j not in ordre]
        ordre.append(max(reste, key=lambda j: recouvrement[ordre[-1], j]))
    return [sorted(ordre[(d + i) % K] for i in range(taille)) for d in range(0, K, max(1, taille // 2))]


def recouvrement(o):
    v = o.vu.float()
    return ((v.T @ v) / v.sum(0).clamp_min(1)[:, None]).cpu().numpy()


def garder_lecture(f, o, reseaux, essais):
    """Ce que les réseaux ont lu, pour rejouer des approches sans les relire : log-cotes par pose, régions de chaque pose, lecture jointe entière."""
    tout = tuple(range(o.K))
    jointe = [o.joint.get((id(r), tout, essais)) for r in reseaux]
    jointe = None if any(x is None for x in jointe) else [(z.half().cpu(), b) for z, b in jointe]
    torch.save({"sv": o.sv.cpu(), "vues": o.vues, "jointe": jointe, "cas": o.cas, "cel": o.cel, "essais": essais}, f)


def reprendre_lecture(f, o, reseaux, essais):
    d = torch.load(f, weights_only=False)
    assert d["cas"] == o.cas and np.array_equal(d["cel"], o.cel) and d["essais"] == essais, f"{f} vient d'un autre réglage"
    o.sv, o.vues = d["sv"].to(o.dev), d["vues"]
    for r, x in zip(reseaux, d["jointe"] or []):
        o.joint[id(r), tuple(range(o.K)), essais] = (x[0].float().to(o.dev), x[1])


# ------------------------------------------------------------------------------------------------ approches

def moyenne_ponderee(o, w):
    """Moyenne des log-cotes des poses qui voient les deux points. `w` : [L, K], nul là où la pose ne voit pas."""
    num, den = torch.zeros(o.L, o.L, device=o.dev), torch.zeros(o.L, o.L, device=o.dev)
    for j in range(o.K):
        wj = w[:, j]
        p = wj[:, None] * wj
        num += o.sv[j].float() * p
        den += p
    return num / den.clamp_min(1e-12), den > 0


def poids_cos(o):
    return o.infos[..., 0].clamp(RASANT, 1) ** 2 * o.vu


def a1(o):
    """Témoin E069 : moyenne pesée par l'inclinaison."""
    return moyenne_ponderee(o, poids_cos(o))


def ordonner(T, quoi):
    """Réduit [K, ...], NaN là où la pose ne voit pas : médiane, moyenne tronquée de 20 % à chaque bout, ou premier quart."""
    n = (~T.isnan()).sum(0)
    s = T.sort(0).values.nan_to_num(0.0)
    prendre = lambda i: s.gather(0, i.clamp_min(0)[None])[0]
    if quoi == "med":
        return (prendre((n - 1) // 2) + prendre(n // 2)) / 2
    if quoi == "bas":
        x = 0.25 * (n - 1).clamp_min(0)
        a = x.floor().long()
        return prendre(a) + (x - a) * (prendre(x.ceil().long()) - prendre(a))
    bas = (0.2 * n).floor().long()
    c = torch.cat([torch.zeros_like(s[:1]), s.cumsum(0)])
    return (prendre_de(c, n - bas) - prendre_de(c, bas)) / (n - 2 * bas).clamp_min(1)


def prendre_de(c, i):
    return c.gather(0, i[None])[0]


def reduction(o, quoi):
    S, ok = torch.zeros(o.L, o.L, device=o.dev), torch.zeros(o.L, o.L, dtype=torch.bool, device=o.dev)
    for lignes in torch.arange(o.L, device=o.dev).split(500):
        vu = (o.vu[lignes][:, None] & o.vu[None]).permute(2, 0, 1)  # [K, lignes, L]
        T = torch.where(vu, o.sv[:, lignes].float(), torch.nan)
        S[lignes], ok[lignes] = ordonner(T, quoi), vu.any(0)
    return S, ok


def a1med(o):
    return reduction(o, "med")


def a1tronq(o):
    return reduction(o, "tronq")


def a1bas(o):
    """Le premier quart : il suffit d'un quart de vues sûres que deux points diffèrent."""
    return reduction(o, "bas")


def poids_information(o):
    i = o.infos
    pres = torch.expm1(3 * i[..., 1])
    return i[..., 0].clamp(RASANT, 1) ** 2 * (0.1 + pres / (pres + 10)) * (0.25 + i[..., 3]) * o.vu


def a2(o):
    """Chaque pose pèse selon ce qu'elle voit du point : inclinaison, couples proches du reflet, étendue des angles."""
    return moyenne_ponderee(o, poids_information(o))


def a2b(o):
    """Plus tranché : le carré du nombre (en logarithme) de couples proches du reflet."""
    return moyenne_ponderee(o, (o.infos[..., 0].clamp(RASANT, 1) ** 2 * (0.02 + o.infos[..., 1] ** 2)) * o.vu)


def joint(o, reseaux, essais, taille=10**6, paires=False, poids=None):
    """A3 : dans chaque passage du réseau, les plongements d'un point se moyennent sur les cadres qui le voient, puis la log-cote des paires.

    `paires` : moyenne des log-cotes entre tous les couples de cadres, au lieu de la log-cote des plongements moyens."""
    num, den = torch.zeros(o.L, o.L, device=o.dev), torch.zeros(o.L, o.L, device=o.dev)
    w = o.vu.float() if poids is None else poids.float()
    for p in paquets(recouvrement(o), taille):
        for z, biais in lire_paquet(o, reseaux, essais, p):
            wp = w[:, p].T  # [cadres, L]
            total = wp.sum(0)
            vu = (total > 0).float()
            for t in range(z.shape[1]):
                zt = z[:, t]
                m = (zt * wp[..., None]).sum(0) / total.clamp_min(1e-12)[:, None]
                c2 = (m * m).sum(1)
                m2 = ((zt * zt).sum(-1) * wp).sum(0) / total.clamp_min(1e-12) if paires else c2
                S = (biais[t] - (m2[:, None] + m2[None] - 2 * m @ m.T)).clamp(-BORNE, BORNE)
                both = vu[:, None] * vu
                num += S * both
                den += both
    return num / den.clamp_min(1e-12), den > 0


def a6conf(o):
    """Les avis tranchés pèsent plus : une pose qui hésite sur une paire compte peu."""
    num, den = torch.zeros(o.L, o.L, device=o.dev), torch.zeros(o.L, o.L, device=o.dev)
    w = poids_cos(o)
    for j in range(o.K):
        s = o.sv[j].float()
        p = w[:, j, None] * w[None, :, j] * (0.05 + (s.abs() / BORNE) ** 2)
        num += s * p
        den += p
    return num / den.clamp_min(1e-12), den > 0


def a6em(o, tours=3):
    """Dawid et Skene : chaque pose a son gain, son biais et son bruit, estimés contre le consensus, qui est refait avec eux."""
    S, ok = a1(o)
    w = poids_cos(o)
    i, j = torch.triu_indices(o.L, o.L, 1, device=o.dev)
    garde = ok[i, j]
    i, j = i[garde][::3], j[garde][::3]  # un tiers des paires suffit à trois nombres par pose
    for _ in range(tours):
        y = torch.tanh(S[i, j] / 2)
        num, den = torch.zeros_like(S), torch.zeros_like(S)
        for k in range(o.K):
            vu = o.vu[i, k] & o.vu[j, k]
            if int(vu.sum()) < 100:
                continue
            s, t = o.sv[k, i[vu], j[vu]].float(), y[vu]
            gain = ((s - s.mean()) * (t - t.mean())).mean() / t.var().clamp_min(1e-3)
            biais = s.mean() - gain * t.mean()
            bruit = (s - biais - gain * t).var().clamp_min(0.25)
            p = w[:, k, None] * w[None, :, k]
            num += p * (gain.clamp_min(0) / bruit) * (o.sv[k].float() - biais)
            den += p * (gain.clamp_min(0) ** 2 / bruit)
        x = num / den.clamp_min(1e-12)  # estimation de la vérité, -1 à 1
        echelle = float((S[i, j] * y).sum() / (y * y).sum().clamp_min(1e-6))
        S = torch.where(den > 0, (echelle * x).clamp(-BORNE, BORNE), S)
    return S, ok


# ------------------------------------------------------------------------------------------------ A5, agrégation apprise

class Agregateur(nn.Module):
    """Fusionne, pour une paire de points, les avis d'un nombre quelconque de poses, sans ordre entre elles.

    Entrée par pose : la log-cote de la paire et ce que la pose voit des deux points (symétrique en les deux points). La sortie part de la moyenne
    pesée par l'inclinaison (A1) et apprend à s'en écarter. `joint` : la log-cote de la lecture jointe entre aussi."""

    def __init__(self, d=64, joint=False):
        super().__init__()
        self.config = {"d": d, "joint": joint}
        n_vue, n_glob = 2 + 3 * N_INFO, 7 + bool(joint)
        self.phi = nn.Sequential(nn.Linear(n_vue, d), nn.GELU(), nn.Linear(d, d), nn.GELU())
        self.avis = nn.Linear(d, 1)
        self.psi = nn.Sequential(nn.Linear(2 * d + n_glob, 2 * d), nn.GELU(), nn.Linear(2 * d, 2 * d), nn.GELU(), nn.Linear(2 * d, 1))
        nn.init.zeros_(self.psi[-1].weight), nn.init.zeros_(self.psi[-1].bias)
        self.a, self.b = nn.Parameter(torch.ones(())), nn.Parameter(torch.zeros(()))

    def forward(self, s, vu, ii, ij, geo, sj=None):
        """`s`, `vu` : [P, K]. `ii`, `ij` : [P, K, N_INFO]. `geo` : [P, 2], distance et accord des normales. `sj` : [P], log-cote jointe."""
        v = vu.float()
        n = v.sum(1).clamp_min(1)
        w = ii[..., 0].clamp(RASANT, 1) ** 2 * ij[..., 0].clamp(RASANT, 1) ** 2 * v
        s1 = (s * w).sum(1) / w.sum(1).clamp_min(1e-12)
        x = torch.cat([s[..., None] / BORNE, (s - s1[:, None])[..., None] / BORNE, ii + ij, (ii - ij).abs(), torch.minimum(ii, ij)], -1)
        h = self.phi(x)
        attention = self.avis(h)[..., 0].masked_fill(~vu, -1e4).softmax(1) * v
        sa = (attention * s).sum(1)
        moy = (h * v[..., None]).sum(1) / n[:, None]
        maxi = h.masked_fill(~vu[..., None], -1e4).amax(1) * vu.any(1, keepdim=True)
        contre = ((s < 0) & vu).float().sum(1) / n
        bas = s.masked_fill(~vu, BORNE).amin(1)
        haut = s.masked_fill(~vu, -BORNE).amax(1)
        glob = [s1 / BORNE, sa / BORNE, contre, bas / BORNE, haut / BORNE, geo[:, 0], geo[:, 1]]
        if self.config["joint"]:
            glob.append(sj / BORNE)
        y = self.psi(torch.cat([moy, maxi, torch.stack(glob, 1)], 1))[:, 0]
        return self.a * s1 + self.b * sa + BORNE * y

    def de_objet(self, o, i, j, sjoint=None):
        """Log-cote des paires (i, j) des points d'un objet."""
        vu = o.vu[i] & o.vu[j]
        s = o.sv[:, i, j].T.float()
        geo = torch.stack([(o.geo[i, :3] - o.geo[j, :3]).norm(dim=1), (o.geo[i, 3:] * o.geo[j, 3:]).sum(1)], 1)
        return self(s * vu, vu, o.infos[i], o.infos[j], geo, None if sjoint is None else sjoint[i, j])


def charger_agregateur(f, dev):
    lu = torch.load(f, map_location=dev, weights_only=False)
    m = Agregateur(**lu["config"]).to(dev).eval()
    m.load_state_dict(lu["poids"])
    return m


@torch.no_grad()
def a5(o, agr, sjoint=None):
    S, ok = torch.zeros(o.L, o.L, device=o.dev), (o.vu.float() @ o.vu.float().T) > 0
    i, j = torch.triu_indices(o.L, o.L, device=o.dev)
    lot = max(1, 2_000_000 // o.K)
    for a, b in zip(i.split(lot), j.split(lot)):
        S[a, b] = agr.de_objet(o, a, b, sjoint).clamp(-BORNE, BORNE)
    return S + S.T - torch.diag(S.diagonal()), ok


def approches(reseaux, essais, agregateurs=()):
    """Nom -> fonction d'un objet déjà lu pose par pose, qui rend (log-cotes [L, L], paires connues)."""
    s = {"a1": a1, "a1med": a1med, "a1tronq": a1tronq, "a1bas": a1bas, "a2": a2, "a2b": a2b, "a6conf": a6conf, "a6em": a6em}
    s["a3"] = lambda o: joint(o, reseaux, essais)
    s["a3p"] = lambda o: joint(o, reseaux, essais, paires=True)
    s["a3w"] = lambda o: joint(o, reseaux, essais, poids=poids_information(o))
    for g in (4, 8, 12):
        s[f"a3g{g}"] = lambda o, g=g: joint(o, reseaux, essais, taille=g)

    def a13(o):
        (x, a), (y, b) = a1(o), joint(o, reseaux, essais)
        return torch.where(a & b, (x + y) / 2, torch.where(a, x, y)), a | b

    s["a13"] = a13
    for nom, m in agregateurs:
        s[nom] = lambda o, m=m: a5(o, m, joint(o, reseaux, essais)[0] if m.config["joint"] else None)
    return s


# ------------------------------------------------------------------------------------------------ niveau de décision lu sur l'objet

NIVEAUX_AUTO = (-2.0, -1.5, -1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0)
TIRAGES = 5
AUTO = 99.0  # dans `decalages`, la carte au niveau choisi sur l'objet
# Règle de `--niveau auto`, la moins mauvaise des règles sans vérité. NON ADOPTÉE (2026-12-27) : sur 40 scènes simulées et `dev2`-24 elle perd 0,02
# et 0,01 sur le meilleur niveau fixe de N+N2, et ne gagne rien sur les objets réels. Le niveau fixe se règle sur le simulé ET `dev2` (0,25 à 0,5).
REGLE = ("plateau", {"long": 2})


def ecarts(S, E):
    """Par niveau : plus faible log-cote moyenne à l'intérieur d'un groupe moins la plus forte entre deux groupes. NaN pour un seul groupe."""
    s = np.full(len(E), np.nan)
    for d, e in enumerate(E):
        if e.max() == 0:
            continue
        u = torch.nn.functional.one_hot(torch.as_tensor(e)).float()
        n = u.sum(0)
        M = (u.T @ S @ u) / (n[:, None] * n[None])
        dedans = M.diagonal().min()
        M.fill_diagonal_(-1e9)
        s[d] = float(dedans - M.max())
    return s


def etudier(o, fonction, ex=None, tirages=TIRAGES):
    """Partitions à tous les `NIVEAUX_AUTO` avec toutes les poses, puis avec deux moitiés disjointes des poses, sur plusieurs tirages.

    Une moitié se fait en masquant ce que les autres poses voient (`o.vu`), ce qui vaut pour toute approche."""
    mini = appuis_min(o.L, int(np.mean([len(p) for p in o.P])))

    def soumettre(S, ok):
        x = S.float().cpu(), ok.cpu(), mini, NIVEAUX_AUTO
        return ex.submit(partager, *x).result if ex else (lambda r=partager(*x): r)

    S, ok = fonction(o)
    plein, vu, h = soumettre(S, ok), o.vu, np.random.default_rng(0)
    travaux = []
    for _ in range(tirages):
        ordre, paire = h.permutation(o.K), []
        for moitie in (ordre[: o.K // 2], ordre[o.K // 2 :]):
            masque = torch.zeros(o.K, dtype=torch.bool, device=o.dev)
            masque[torch.as_tensor(moitie, device=o.dev)] = True
            o.vu = vu & masque
            paire.append((soumettre(*fonction(o)), o.vu.any(1).cpu().numpy()))
        o.vu = vu
        travaux.append(paire)
    E = plein()
    return {"plein": E.astype(np.uint8), "ecart": ecarts(S.float().cpu(), E), "niveaux": NIVEAUX_AUTO,
            "moities": [(a().astype(np.uint8), b().astype(np.uint8), va & vb) for (a, va), (b, vb) in travaux]}


def stabilite(etude):
    """Accord (ARI) entre les deux moitiés à chaque niveau, moyenne des tirages, sur les points que les deux voient. NaN où tout est réuni."""
    from donnees.evaluation import ari

    E = etude["plein"]
    return np.array([np.mean([ari(a[d][c], b[d][c]) for a, b, c in etude["moities"]]) if E[d].max() else np.nan for d in range(len(E))])


def regle(etude, nom, p, s=None):
    """Numéro du niveau retenu dans `NIVEAUX_AUTO`, ou rien : l'objet est d'une seule matière.

    `fixe` : toujours le même. `stable` : la plus forte stabilité entre moitiés (moins `rappel` fois l'écart au niveau `centre`), une seule matière sous
    `tau`. `separe` : parmi les niveaux au moins aussi stables que `tau` et que `part` de la meilleure stabilité, celui qui sépare le plus. `plateau` :
    le milieu du plus long palier du nombre de matières, une seule matière s'il est plus court que `long`. `ecart` : la partition aux groupes les mieux
    séparés, une seule matière sous `g0`."""
    niv, E = etude["niveaux"], etude["plein"]
    K = E.max(1).astype(int) + 1
    plusieurs = np.flatnonzero(K >= 2)
    if nom == "fixe":
        return niv.index(p["niveau"])
    if not len(plusieurs):
        return None
    if nom == "ecart":
        i = plusieurs[np.argmax(etude["ecart"][plusieurs])]
        return None if etude["ecart"][i] < p["g0"] else int(i)
    if nom == "plateau":
        paliers = [[plusieurs[0]]]
        for i in plusieurs[1:]:
            paliers[-1].append(i) if i == paliers[-1][-1] + 1 and K[i] == K[paliers[-1][-1]] else paliers.append([i])
        long = max(paliers, key=len)
        return None if len(long) < p["long"] else int(long[len(long) // 2])
    s = stabilite(etude) if s is None else s
    if nom == "stable":
        note = s[plusieurs] - p["rappel"] * np.abs(np.array(niv)[plusieurs] - p["centre"])
        i = plusieurs[np.argmax(note)]
        return None if s[i] < p["tau"] else int(i)
    assert nom == "separe", nom
    bons = plusieurs[s[plusieurs] >= max(p["tau"], p["part"] * np.nanmax(s))]
    return int(bons[0]) if len(bons) else None


def au_niveau(etude, i):
    return etude["plein"][i] if i is not None else np.zeros_like(etude["plein"][0])


# ------------------------------------------------------------------------------------------------ partition et report

def mourir_avec_le_parent():
    """Sans cela un ouvrier survit à son parent tué, et garde sa mémoire (des dizaines de Go après quelques arrêts, le 2026-12-27)."""
    if sys.platform == "linux":
        import ctypes

        ctypes.CDLL(None).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG

def partager(S, ok, mini, decalages=DECALAGES):
    """Matière de chaque point, à chaque décalage [D, L]. Sur processeur, pour tourner dans un ouvrier."""
    torch.set_num_threads(1)
    S, _ = completer(S.float(), ok)
    S = (S + S.T) / 2
    r, groupes = deux_matrices(S, S, mini, list(decalages))
    return np.stack([g[r] for g in groupes]).astype(np.int64)


def lancer(o, fonction, ex=None, decalages=DECALAGES):
    """Log-cotes de l'approche sur GPU, puis partition chez un ouvrier. Rend un appel qui donne la matière des points."""
    S, ok = fonction(o)
    x = S.float().cpu(), ok.cpu(), appuis_min(o.L, int(np.mean([len(p) for p in o.P]))), tuple(decalages)
    return ex.submit(partager, *x).result if ex else lambda: partager(*x)


def voter(regions, etiquettes, K):
    s = np.zeros((int(regions.max()) + 1, K))
    np.add.at(s, (regions, etiquettes), 1)
    return s.argmax(1)


def reporter(o, matiere):
    """Cartes de chaque pose à chaque décalage, par vote des régions de la pose et par point le plus proche. Numéros communs à toutes les poses."""
    regions, proche = [], []
    for j, v in enumerate(o.vues):
        h = 3 * o.pas[j]
        sur, touche = np.zeros(len(o.P[j]), np.int64), (o.N[j] * o.N[j]).sum(1) > 0.25
        sur[touche] = cKDTree(np.c_[o.pP, h * o.pN]).query(np.c_[o.P[j][touche], h * o.N[j][touche]])[1]
        r, p = [], []
        for e in matiere:
            K = int(e.max()) + 1
            r.append(voter(v["reg_appuis"], e[sur[v["ia"]]], K)[v["regions"]])
            p.append(e[sur])
        regions.append(np.stack(r).astype(np.uint8))
        proche.append(np.stack(p).astype(np.uint8))
    return regions, proche


def ecrire(dossier, o, cartes, decalages=DECALAGES, choisi=None):
    dossier.mkdir(parents=True, exist_ok=True)
    i = choisi if choisi is not None else decalages.index(0.5) if 0.5 in decalages else 0
    for c, t, place in zip(o.cas, cartes, o.place):
        np.savez_compressed(dossier / f"{c}.npz", e=t[i], tous=t, decalages=np.array(decalages), **{k: np.asarray(v) for k, v in place.items()})


def traiter(o, nom, matiere, sortie, decalages=DECALAGES, choisi=None):
    """Reporte la matière des points dans les poses et écrit tout. Rend le nombre de matières à chaque décalage."""
    regions, proche = reporter(o, matiere)
    ecrire(sortie / nom, o, regions, decalages, choisi)
    ecrire(sortie / f"{nom}_proche", o, proche, decalages, choisi)
    for d in (sortie / nom, sortie / f"{nom}_proche"):
        garder_surface(d, o, matiere, decalages)
    return [int(e.max()) + 1 for e in matiere]


def garder_surface(dossier, o, matiere, decalages):
    np.savez_compressed(dossier / f"{o.nom}_surface.npz", points=o.pP, normales=o.pN, matiere=matiere.astype(np.uint8), decalages=np.array(decalages),
                        idx=o.idx.astype(np.int32), pose=o.pose.astype(np.int16), cellule=o.cel.astype(np.int32), cas=np.array(o.cas))


def principal(a):
    from affinite_contexte.garde import GARDE_VERITE

    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    charges = [charger(p, dev) for p in a.poids.split(",")]
    # `--ensembles N=0;N2=1;NN2=0,1` : un sous-dossier par ensemble de réseaux, chaque réseau n'étant lu qu'une fois
    ensembles = [(n, [charges[int(i)] for i in r.split(",")]) for n, r in (x.split("=") for x in a.ensembles.split(";"))] if a.ensembles else [("", charges)]
    agr = [(Path(f).stem, charger_agregateur(f, dev)) for f in (a.agregateur.split(",") if a.agregateur else [])]
    noms = a.approches.split(",") + [n for n, _ in agr if n not in a.approches.split(",")]
    assert all(n in approches(charges, a.essais, agr) or n == "vue" for n in noms), noms
    a.sortie.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.fils, mp_context=multiprocessing.get_context("spawn"), initializer=mourir_avec_le_parent) as ex, GARDE_VERITE, torch.no_grad():
        for objet, cas in objets_de(a.rasters, a.objets and a.objets.split(",")).items():
            if len(cas) < 2 or all((a.sortie / e / n / f"{cas[-1][0]}.npz").exists() for e, _ in ensembles for n in noms):
                continue
            t0 = time.time()
            o = Objet([c for c, _ in cas], [f for _, f in cas], dev, a.points, a.faces)
            o.nom = objet
            for e, reseaux in ensembles:
                t1, sortie, tout = time.time(), a.sortie / e, approches(reseaux, a.essais, agr)
                gardee = sortie / f"{objet}_lecture.pt"
                if gardee.exists():
                    reprendre_lecture(gardee, o, reseaux, a.essais)
                else:
                    lire_vues(o, reseaux, a.essais, ex)
                lecture = time.time() - t1
                if "vue" in noms:
                    ecrire(sortie / "vue", o, [v["cartes"].astype(np.uint8) for v in o.vues])
                    garder_surface(sortie / "vue", o, np.zeros((len(DECALAGES), o.L), np.uint8), DECALAGES)
                t2 = time.time()
                if a.niveau == "auto":  # le décalage se choisit sur l'objet : la carte écrite (`e`) est celle de ce niveau
                    suite = []
                    for n in (x for x in noms if x != "vue"):
                        etude = etudier(o, tout[n], ex, TIRAGES if REGLE[0] in ("stable", "separe") else 0)
                        i = regle(etude, *REGLE)
                        matiere = np.stack([*(etude["plein"][NIVEAUX_AUTO.index(d)] for d in DECALAGES), au_niveau(etude, i)])
                        K = traiter(o, n, matiere, sortie, DECALAGES + (AUTO,), len(DECALAGES))
                        suite.append(f"{n} niveau {'réuni' if i is None else NIVEAUX_AUTO[i]} K {K[-1]}")
                else:
                    travaux = [(n, lancer(o, tout[n], ex)) for n in noms if n != "vue"]
                    suite = [f"{n} K {traiter(o, n, matiere(), sortie)[DECALAGES.index(0.5)]}" for n, matiere in travaux]
                suite.append(f"approches {time.time() - t2:.0f} s")
                if a.garder and not gardee.exists():
                    sortie.mkdir(parents=True, exist_ok=True)
                    garder_lecture(gardee, o, reseaux, a.essais)
                print(f"{objet} {e} {o.K} poses, {o.L} points, lecture {lecture:.0f} s |", " | ".join(suite), flush=True)
            giga = torch.cuda.max_memory_allocated() / 2**30 if dev.type == "cuda" else 0
            print(f"{objet} en {time.time() - t0:.0f} s, mémoire GPU au plus {giga:.1f} Go", flush=True)
            del o
            torch.cuda.empty_cache()
    assert GARDE_VERITE.verite_open_count == 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rasters", type=Path)
    p.add_argument("sortie", type=Path)
    p.add_argument("--poids", required=True)
    p.add_argument("--faces", type=Path, help="dossier de `labo.face` des mêmes rasters, pour un réseau qui lit le relief de face (E101)")
    p.add_argument("--approches", default="vue,a1,a1med,a1tronq,a1bas,a2,a2b,a6conf,a6em,a3,a3p,a3w,a3g4,a3g8,a13")
    p.add_argument("--agregateur", default="")
    p.add_argument("--ensembles", default="")
    p.add_argument("--niveau", default="", choices=["", "auto"], help="auto : le niveau de décision se lit sur l'objet (`REGLE`)")
    p.add_argument("--garder", action="store_true", help="écrit ce que les réseaux ont lu, pour ajouter des approches sans les relire")
    p.add_argument("--objets")
    p.add_argument("--essais", type=int, default=8)
    p.add_argument("--points", type=int, default=POINTS)
    p.add_argument("--fils", type=int, default=8)
    principal(p.parse_args())
