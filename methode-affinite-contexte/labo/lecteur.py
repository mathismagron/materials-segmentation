"""E182 : lire au pixel ce que chaque lampe change, relief et reflet ensemble. La trame (E152) étendue au reflet, apprise sur des matières mesurées.

    python -m labo.lecteur fonds <sortie.pt> [--btf <dossier>] [--banque <dossier>] [--simulees 500]
    python -m labo.lecteur apprendre <sortie.pt> --fonds <fonds.pt> [--pas 4000] [--graine 1] [--sans_reflet]
    python -m labo.lecteur decrire <fenêtres de labo.fenetres pieces> <sortie> --tetes <tete.pt> [<tete.pt> ...] --objets a,b

Pourquoi. E179 : dans une fenêtre de vraies photos sous 30 lampes, ce qui reste quand on retire à chaque pixel tout ce qu'un mat peut faire sépare daim et lacet, tige et talon, les sept matières de `Shoe`. Mais une distance écrite à la main
n'en fait pas un bon avis : chaque couple demande d'autres traits. La trame a eu la même histoire : sa moyenne n'apportait rien (E135), une métrique apprise sur 315 tissus a tout changé.

1. Une fenêtre de 5 mm est posée dans le plan tangent, un point tous les 0,25 mm. Les directions des lampes et de la caméra y sont connues, donc rien ne dépend du dispositif (P8).
2. À chaque pixel, moindres carrés sur les directions des lampes : trois inconnues, tout ce qu'un mat peut faire. On en garde les deux pentes. Le reste est rangé selon le demi-vecteur de chaque lampe : des cartes qui disent d'où vient
   chaque petit reflet (`cartes`). Elles sont données deux fois, en valeur vraie (un reflet ne dépend pas de la couleur) et rapportées à la clarté (une ombre fine en dépend).
3. La même matière est vue en plusieurs clartés à l'apprentissage, sans que son reflet change : un tissu noir et le même en jaune ne font qu'une matière (E165, E179).
4. Le réseau reçoit la fiabilité de la fenêtre (clarté, bruit attendu, part de lampes utiles, inclinaison) et rend un poids avec sa description. Une pièce illisible n'a pas d'avis : sa cote tend vers zéro.

Matières : 315 tissus d'UBOFAB19 (reflet de Ward mesuré à 0,07 mm, sens des fils compris), 84 matières d'UBO2014 photographiées sous 151 lampes et 151 vues, et des matières simulées (plastiques, mousses, caoutchoucs, cuirs, papiers) pour
ce que Bonn n'a pas. Les tissus de contrôle des auteurs et les numéros 11 et 12 de chaque classe d'UBO2014 ne servent qu'au contrôle. Recherche seulement : ni ces mesures ni une tête apprise dessus ne se republient sans le dire.
"""

import argparse
import json
import math
import random
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

MM, N, FIN = 0.25, 20, 2          # mm entre deux points, points de côté, points de texture par point et par axe
COTE = 288                        # points de texture gardés de côté : 36 mm
PAQUET = 8                        # fenêtres d'un paquet, comme dans une pièce
CANAUX, D = 23, 24


# ------------------------------------------------------------------------------------------------ les matières


def _axf(chemin):
    """[8, COTE, COTE] : pentes (2), contraste, force du reflet, deux rugosités, sens des fils, réflectance de face. Lignes vers le haut."""
    import cv2

    with np.load(chemin) as z:
        c, pas = {k: z[k].astype(np.float32) for k in ("rho", "ks", "n", "a", "angle", "f0")}, float(z["pas"])
    n = c["n"]
    angle = c["angle"]
    x = np.stack([n[..., 0] / n[..., 2].clip(0.25), n[..., 1] / n[..., 2].clip(0.25), c["rho"].mean(-1) / c["rho"].mean(), c["ks"].mean(-1), *np.moveaxis(c["a"], -1, 0), np.cos(2 * angle), np.sin(2 * angle), c["f0"]], -1)
    k = pas * FIN / MM
    x = cv2.resize(cv2.GaussianBlur(x[..., :4], (0, 0), max(0.4 / k - 0.4, 0.05)), None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.resize(x[..., 4:8], None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.resize(x[..., 8:], None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    x = np.concatenate([x[0], x[1], x[2][..., None] if x[2].ndim == 2 else x[2]], -1)[::-1]
    return _cadre(np.stack([x[..., 0], x[..., 1], x[..., 2], x[..., 3], x[..., 4], x[..., 5], 0.5 * np.arctan2(x[..., 7], x[..., 6]), x[..., 8]]))


def _cadre(x):
    """Une plaque plus petite que `COTE` se répète en miroir."""
    if min(x.shape[1:]) < COTE:
        h, w = x.shape[1:]
        m = x[:, :, ::-1].copy()
        m[0], m[6] = -m[0], -m[6]
        x = np.concatenate([x, m] * (COTE // (2 * w) + 1), 2)[:, :, :COTE]
        m = x[:, ::-1].copy()
        m[1], m[6] = -m[1], -m[6]
        x = np.concatenate([x, m] * (COTE // (2 * h) + 1), 1)
    a, b = ((s - COTE) // 2 for s in x.shape[1:])
    return np.ascontiguousarray(x[:, a:a + COTE, b:b + COTE], np.float16)


SIMULEES = {"plastique_brillant": 3, "plastique_satine": 3, "plastique_mat": 3, "caoutchouc": 2, "mousse": 3, "cuir_lisse": 1, "cuir_graine": 1, "daim": 1.5, "tissu": 1.5, "tissu_duveteux": 1, "satin": 1, "laque": 1, "papier": 0.7, "bois_brut": 0.5,
            "bois_verni": 0.5, "pierre_polie": 0.4, "pierre_brute": 0.4, "terre_cuite": 0.4, "email": 0.4, "metal": 2}


def _simulee(tache):
    """Une matière du simulateur, à plat : son relief, une rugosité, une réflectance. Et ce qui la nomme, pour ne pas opposer deux matières qu'on ne saurait distinguer."""
    import cv2

    graine, banque, cotes = tache
    alea = random.Random(graine)
    from labo.sim2.matieres import METAUX, SORTES

    sorte = alea.choices(list(SIMULEES), list(SIMULEES.values()))[0]
    x = np.zeros((8, COTE, COTE), np.float32)
    x[2], x[3] = 1, 1
    if sorte == "metal":
        r, f0, tuiles, lisse = math.exp(alea.uniform(math.log(0.1), math.log(0.6))), alea.uniform(0.35, 0.9), ("brosse_droit", "brosse_circulaire", "sable", "martele", "fonderie", "tourne"), 0.4
        assert METAUX
    else:
        s = SORTES[sorte]
        r, f0, tuiles, lisse = alea.uniform(*s["r"]), alea.uniform(*s["f0"]), s["tuiles"], s["lisse"]
        if s.get("vernis"):
            r = min(r, alea.uniform(0.06, 0.25))
    x[4] = x[5] = max(r * r, 0.012)
    x[7] = f0
    nom = "lisse"
    if alea.random() >= lisse:
        nom, g = alea.choice(tuiles), alea.randrange(16)
        if f"relief-{nom}-{g}" in cotes:
            p = -np.load(Path(banque) / f"relief-{nom}-{g}.npy", mmap_mode="r")[..., :2].astype(np.float32)[::-1]
            k = cotes[f"relief-{nom}-{g}"] / len(p) * FIN / MM
            p = np.stack([cv2.resize(cv2.GaussianBlur(p[..., j], (0, 0), max(0.5 / k - 0.5, 0.05)), None, fx=k, fy=k, interpolation=cv2.INTER_AREA) for j in (0, 1)], -1)
            m = math.ceil(COTE / min(p.shape[:2]))
            x[:2] = np.moveaxis(np.tile(p, (m, m, 1))[:COTE, :COTE], -1, 0) * math.exp(alea.gauss(0, 0.35))
            if nom == "brosse_droit":
                x[4] = np.clip(3 * x[4], 0, 0.6)
    return x.astype(np.float16), {"sorte": sorte, "relief": nom, "r": r, "f0": f0}


def fonds(a):
    """Toutes les matières en un fichier : `cartes` [T, 8, COTE, COTE], `noms`, `controle`, `douteux` (couples qu'on n'oppose pas)."""
    table = json.loads((a.btf / "fiches.json").read_text(encoding="utf-8"))
    axf = sorted(x for x in table if x.startswith("axf") and (a.btf / f"{x}.npz").exists())
    cotes = {k: v["cote"] for k, v in json.loads((a.banque / "fiches.json").read_text(encoding="utf-8")).items() if k.startswith("relief-")}
    with ProcessPoolExecutor(a.fils) as ex:
        C = list(ex.map(_axf, [a.btf / f"{x}.npz" for x in axf], chunksize=4))
        S = list(ex.map(_simulee, [(g, str(a.banque), cotes) for g in range(a.simulees)], chunksize=4))
    noms = axf + [f"sim{g}" for g in range(a.simulees)]
    T = len(noms)
    J = torch.zeros(T, T, dtype=torch.bool)
    ou = {x: i for i, x in enumerate(noms)}
    for x in axf:
        for y in table[x].get("proches", ()):
            if y in ou:
                J[ou[x], ou[y]] = J[ou[y], ou[x]] = True
    f = [s[1] for s in S]
    for i in range(len(f)):
        for j in range(i):  # même relief, ou aucun des deux, et reflets voisins : rien ne les distingue
            if f[i]["relief"] == f[j]["relief"] and abs(math.log(f[i]["r"] / f[j]["r"])) < 0.35 and abs(math.log(f[i]["f0"] / f[j]["f0"])) < 0.7:
                J[len(axf) + i, len(axf) + j] = J[len(axf) + j, len(axf) + i] = True
    controle = torch.tensor([bool(table[x].get("controle")) for x in axf] + [g % 10 == 0 for g in range(a.simulees)])
    a.sortie.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"cartes": torch.from_numpy(np.stack(C + [s[0] for s in S])), "noms": noms, "controle": controle, "douteux": J, "fiches": f, "btf": sorted(x for x in table if (a.btf / f"{x}.btf").exists())}, a.sortie)
    print(T, "matières,", int(controle.sum()), "de contrôle,", int(J.sum()) // 2, "couples douteux", flush=True)


# ------------------------------------------------------------------------------------------------ photographier une matière


def dispositif(m, dev, g):
    """`m` conditions de prise de vue : (caméra [m, 3], lampes [m, L, 3], lampes utiles [m, L]) dans le plan tangent. Le nombre de lampes, leur écart à la caméra et l'inclinaison sont tirés au hasard : aucun dôme n'est appris (P8)."""
    u = lambda *s: torch.rand(*s, device=dev, generator=g)
    L = int(torch.randint(14, 31, (), device=dev, generator=g))
    t, p = torch.acos(1 - 0.5 * u(m)), 2 * math.pi * u(m)
    v = torch.stack([t.sin() * p.cos(), t.sin() * p.sin(), t.cos()], -1)
    bas, haut = math.radians(4) + math.radians(14) * u(m, 1), math.radians(32) + math.radians(30) * u(m, 1)
    ct = haut.cos() + (bas.cos() - haut.cos()) * u(m, L)
    q = 2 * math.pi * (torch.arange(L, device=dev) * 0.381966 + u(m, 1))
    st = (1 - ct**2).clamp_min(0).sqrt()
    e = F.normalize(torch.linalg.cross(v, v.new_tensor([0.31, 0.95, 0.05]).expand_as(v)), dim=-1)
    f = torch.linalg.cross(v, e)
    l = ct[..., None] * v[:, None] + (st * q.cos())[..., None] * e[:, None] + (st * q.sin())[..., None] * f[:, None]
    absentes = torch.rand(m, L, device=dev, generator=g) < 0.45 * u(m, 1) ** 1.5  # l'ombre portée d'une autre pièce : 19 lampes utiles sur 30 en moyenne sur `sneakers`, 25 sur `Shoe`
    return v, l, (l[..., 2] > 0.12) & ~absentes


def lire_cartes(C, i, dev, g):
    """Fenêtres [m, 8, k, k] des matières `i` [m], place et rotation au hasard par fenêtre et par paquet. Les pentes et le sens des fils tournent avec elles."""
    m, k = len(i), N * FIN
    angle = (2 * math.pi * torch.rand(m // PAQUET, device=dev, generator=g)).repeat_interleave(PAQUET)
    R = torch.stack([torch.stack([angle.cos(), -angle.sin()], -1), torch.stack([angle.sin(), angle.cos()], -1)], 1)
    x = torch.arange(k, device=dev) - (k - 1) / 2
    y, x = torch.meshgrid(x, x, indexing="ij")
    r = 0.75 * k
    centre = r + torch.rand(m, 2, device=dev, generator=g) * (COTE - 2 * r)
    p = torch.einsum("mij,gj->mgi", R, torch.stack([x, y], -1).view(-1, 2)) + centre[:, None]
    t = torch.cat([F.grid_sample(C[i[a:a + 160]].float(), ((2 * p[a:a + 160] + 1) / COTE - 1)[:, None], mode="nearest", align_corners=False)[:, :, 0] for a in range(0, m, 160)])
    pente = torch.einsum("mji,mjg->mig", R, t[:, :2])
    return torch.cat([pente, t[:, 2:6], (t[:, 6] - angle[:, None])[:, None], t[:, 7:]], 1)


def eclairer(t, v, l, rho):
    """Photos [m, L, k²] d'une matière `t` [m, 8, k²] : albédo x ombrage + reflet de Ward, sans échelle à deviner. `rho` [m]."""
    n = F.normalize(torch.stack([t[:, 0], t[:, 1], torch.ones_like(t[:, 0])], -1), dim=-1)  # [m, g, 3]
    x = F.normalize(torch.stack([1 - n[..., 0] ** 2, -n[..., 0] * n[..., 1], -n[..., 0] * n[..., 2]], -1), dim=-1)
    y = torch.linalg.cross(n, x)
    c, s = t[:, 6].cos()[..., None], t[:, 6].sin()[..., None]
    x, y = c * x + s * y, c * y - s * x
    h = l + v[:, None]  # [m, L, 3]
    dot = lambda a: torch.einsum("mgi,mli->mlg", a, h)
    hn, hh = dot(n).clamp_min(1e-3), (h * h).sum(-1)[..., None]
    ax, ay = t[:, 4, None].clamp_min(0.012), t[:, 5, None].clamp_min(0.012)
    lobe = (-((dot(x) / ax) ** 2 + (dot(y) / ay) ** 2) / hn**2).exp() * hh / (math.pi * ax * ay * hn**4)
    hv = ((h * v[:, None]).sum(-1) / hh[..., 0].sqrt()).clamp(0, 1)[..., None]
    f0 = t[:, 7, None]
    fresnel = f0 + (1 - f0) * (1 - hv) ** 5
    cos = torch.einsum("mgi,mli->mlg", n, l).clamp_min(0)
    vu = torch.einsum("mgi,mi->mg", n, v) > 0
    return (rho[:, None, None] * t[:, 2, None] + math.pi * t[:, 3, None] * lobe * fresnel).clamp_max(30) * cos * vu[:, None]


def photographier(I, v, dev, g):
    """Ce qu'une vraie photo laisse : la moyenne dans chaque pixel, un pixel plus gros quand la surface penche, une lampe un peu mal étalonnée, du bruit. Par paquet. `I` [m, L, k²] vers [m, L, N, N], et le bruit attendu d'un blanc."""
    m, L = I.shape[:2]
    k = N * FIN
    P = m // PAQUET
    u = lambda *s: torch.rand(*s, device=dev, generator=g)
    n = lambda *s: torch.randn(*s, device=dev, generator=g)
    I = F.avg_pool2d(I.view(m, L, k, k), FIN)
    sortie = []
    for J, vj in zip(I.split(max(PAQUET, m // 6 // PAQUET * PAQUET)), v.split(max(PAQUET, m // 6 // PAQUET * PAQUET))):  # six finesses par lot
        t = float(vj[:, 2].mean().clamp_min(0.5))
        fin = [max(6, min(N, round(N / (float(torch.exp(math.log(0.8) + 0.9 * u(())))) / a))) for a in (t, 1)]
        sortie.append(J if fin == [N, N] else F.interpolate(F.interpolate(J, fin, mode="area"), (N, N), mode="bilinear", align_corners=False))
    I = torch.cat(sortie)
    lampe = torch.exp(0.03 * n(P, L)).repeat_interleave(PAQUET, 0)
    lu, grain = (torch.exp(math.log(a) + math.log(b / a) * u(P)).repeat_interleave(PAQUET) for a, b in ((4e-4, 1e-2), (1e-5, 4e-4)))
    I = I * lampe[..., None, None]
    return I + (lu[:, None, None, None] ** 2 + grain[:, None, None, None] * I).sqrt() * n(*I.shape)


# ------------------------------------------------------------------------------------------------ des photos aux cartes


def bases(h):
    """Sept fonctions du demi-vecteur [..., 2] : la part commune, quatre directions, un coeur et un anneau."""
    x, y = h[..., 0] / 0.35, h[..., 1] / 0.35
    r2 = (h**2).sum(-1)
    return torch.stack([torch.ones_like(x), x, y, x**2 - y**2, 2 * x * y, (-r2 / (2 * 0.1**2)).exp(), (-r2 / (2 * 0.22**2)).exp()], -1)


def cartes(I, bon, masque, v, l):
    """[m, CANAUX, N, N]. `I` [m, L, N, N], `bon` [m, L] lampes qui éclairent la fenêtre, `masque` [m, N, N] pixels de la matière. Les lampes absentes ne comptent pas."""
    w = bon.float()
    m_ = (I * w[..., None, None]).sum(1) / w.sum(1).clamp_min(1)[:, None, None]
    m_ = m_.clamp_min(1e-3)
    A = l * w[..., None]
    inv = torch.linalg.inv(torch.einsum("mli,mlj->mij", A, A) + 1e-3 * torch.eye(3, device=I.device))
    b = torch.einsum("mij,mlj,mlyx->miyx", inv, A, I / m_[:, None])
    R = (I / m_[:, None] - torch.einsum("mli,miyx->mlyx", l, b)) * w[..., None, None]
    h = F.normalize(l + v[:, None], dim=-1)
    B = bases(h[..., :2]) * w[..., None]
    k = torch.einsum("mlk,mlyx->mkyx", B, R) / B.abs().sum(1).clamp_min(1)[..., None, None]
    bz = b[:, 2:].clamp_min(0.15)
    pente = (b[:, :2] / bz).clamp(-1.5, 1.5)
    M = masque[:, None].float()
    aire = M.sum((2, 3), keepdim=True).clamp_min(1)
    # la courbure de la pièce : un plan retiré aux pentes, sur les seuls pixels de la matière
    g = torch.linspace(-1, 1, N, device=I.device)
    yy, xx = torch.meshgrid(g, g, indexing="ij")
    P = torch.stack([torch.ones_like(xx), xx, yy]).view(3, -1)
    W = M.view(len(M), 1, -1) * P
    c = torch.linalg.solve(torch.einsum("mig,jg->mij", W, P) + 1e-2 * torch.eye(3, device=I.device), torch.einsum("mig,mcg->mic", W, pente.flatten(2)))
    pente = pente - torch.einsum("mic,ig->mcg", c, P).view_as(pente)
    doux = lambda x: x.sign() * x.abs().log1p()
    energie = (R**2).sum(1, keepdim=True) / w.sum(1).clamp_min(1)[:, None, None, None]
    clair = (m_[:, None] * M).sum((2, 3), keepdim=True) / aire
    flou = (I * w[..., None, None] * M).sum(1, keepdim=True)
    autour = F.avg_pool2d(F.pad(flou, (1, 1, 1, 1), mode="replicate"), 3, 1)
    grain = (((flou - autour) * M).square().sum((2, 3), keepdim=True) / aire).sqrt() / (w.sum(1)[:, None, None, None] * clair)
    un = torch.ones_like(M)
    X = torch.cat([pente / 0.25, doux(k / 0.05), doux(k * m_[:, None] / 0.02), 0.5 * (energie + 1e-6).log() + 2.5, 0.5 * (energie * m_[:, None] ** 2 + 1e-7).log() + 3.5,
                   un * (clair.log() + 1.5) / 1.2, un * 2 * (w.mean(1)[:, None, None, None] - 0.8), un * (grain + 1e-4).log() / 2 + 1, un * 4 * (v[:, 2, None, None, None] - 0.8)], 1)
    return torch.cat([X.clamp(-6, 6) * M, M], 1)


class Lecteur(nn.Module):
    """Description d'une fenêtre, et son poids : ce que la fenêtre a de sûr. `reflet=False` : le témoin, qui ne voit que les pentes et la fiabilité."""

    def __init__(self, c=48, reflet=True):
        super().__init__()
        bloc = lambda i, o, pas=1: nn.Sequential(nn.Conv2d(i, o, 3, pas, 1), nn.GroupNorm(4, o), nn.GELU())
        self.corps = nn.Sequential(bloc(CANAUX, c), bloc(c, c), bloc(c, 2 * c, 2), bloc(2 * c, 2 * c), bloc(2 * c, 3 * c, 2), bloc(3 * c, 3 * c))
        self.tete = nn.Sequential(nn.Linear(6 * c, 160), nn.GELU(), nn.Linear(160, D + 1))
        nn.init.constant_(self.tete[-1].bias[D:], 1.0)
        self.biais = nn.Parameter(torch.tensor(2.0))
        self.reflet = reflet
        voir = torch.ones(CANAUX)
        if not reflet:
            voir[2:18] = 0
        self.register_buffer("voir", voir.view(1, -1, 1, 1))

    def forward(self, X):
        x = self.corps(X * self.voir)
        M = F.adaptive_max_pool2d(X[:, -1:], x.shape[-2:])
        moyenne = (x * M).sum((2, 3)) / M.sum((2, 3)).clamp_min(1)
        y = self.tete(torch.cat([moyenne, (x * M - 10 * (1 - M)).amax((2, 3))], 1))
        return y[:, :D], F.softplus(y[:, D])


def reunir(z, w, g, n):
    """Description et sûreté de `n` groupes de fenêtres. La sûreté monte vers 1 avec le poids total."""
    s = torch.zeros(n, device=z.device).index_add_(0, g, w)
    return torch.zeros(n, z.shape[1], device=z.device).index_add_(0, g, z * w[:, None]) / s.clamp_min(1e-6)[:, None], 1 - torch.exp(-s / 4)


def cote(Z, c, biais):
    """Cote entre groupes : biais moins distance au carré, ramenée vers zéro quand l'un des deux ne se lit pas."""
    return (biais - torch.cdist(Z, Z).square()) * c[:, None] * c[None]


# ------------------------------------------------------------------------------------------------ apprendre


def coupe(m, dev, g):
    """Masques [m, N, N] : une fois sur deux la fenêtre entière, sinon une bande ou un demi-plan, comme dans une pièce étroite."""
    x = torch.linspace(-1, 1, N, device=dev)
    y, x = torch.meshgrid(x, x, indexing="ij")
    u = lambda: torch.rand(m, 1, 1, device=dev, generator=g)
    a = 2 * math.pi * u()
    d = a.cos() * x + a.sin() * y
    s = u() * 1.2 - 0.3
    bande = 0.3 + 0.7 * u()
    M = torch.where(u() < 0.5, d < s + 0.35, d.abs() < bande)
    return torch.where(u() < 0.5, torch.ones_like(M), M)


class Mesurees:
    """Les BTF d'UBO2014 comme matières de plus : photographiées par interpolation de vraies photos."""

    def __init__(self, noms, dossier, dev):
        from labo.sim2 import mesurees

        self.m, self.noms, self.dev = mesurees, noms, dev
        self.mats = [mesurees.lire(Path(dossier) / f"{n}.btf", dev) for n in noms]

    @torch.no_grad()
    def photos(self, i, v, l, g):
        """[PAQUET, L, k²] d'une matière, dans une condition."""
        mat, k = self.mats[i], N * FIN
        a = 2 * math.pi * torch.rand((), device=self.dev, generator=g)
        R = torch.stack([torch.stack([a.cos(), -a.sin()]), torch.stack([a.sin(), a.cos()])])
        x = (torch.arange(k, device=self.dev) - (k - 1) / 2) * MM / FIN
        y, x = torch.meshgrid(x, x, indexing="ij")
        r = 0.75 * k * MM / FIN
        centre = r + torch.rand(PAQUET, 1, 2, device=self.dev, generator=g) * (mat.cote_mm - 2 * r)
        st = (torch.stack([x, y], -1).view(-1, 2) @ R.T + centre).reshape(-1, 2)
        t = self.m.texels(mat, st)[0]
        tourner = lambda d: torch.cat([d[..., :2] @ R.T, d[..., 2:]], -1)
        r_ = self.m.rapport(mat, t, tourner(v).expand(len(t), 3), tourner(l).expand(len(t), *l.shape))
        return (r_.mean(-1) * l[:, 2].clamp_min(0.05)).view(PAQUET, k * k, -1).transpose(1, 2)


def lot(fonds_, C, mesurees, choix, choix_btf, dev, g, par_matiere=2):
    """Un lot : `cartes` de chaque fenêtre, numéro de matière de chaque paquet, couples à ne pas juger."""
    i = choix.repeat_interleave(par_matiere)
    P = len(i) + len(choix_btf) * par_matiere
    v, l, utile = dispositif(P, dev, g)
    # clarté : une base commune à la moitié des paquets, pour que la clarté ne dise rien, et la même matière souvent en deux clartés
    r = torch.exp(math.log(0.03) + math.log(0.8 / 0.03) * torch.rand(P, device=dev, generator=g))
    r = torch.where(torch.rand(P, device=dev, generator=g) < 0.5, r[:1], r)
    rep = lambda x: x.repeat_interleave(PAQUET, 0)
    I = []
    for a in range(0, len(i), 16):
        s = slice(a, min(a + 16, len(i)))  # les paquets d'après sont ceux des BTF
        t = lire_cartes(C, rep(i[s]), dev, g)
        t[:, :2] = t[:, :2] * rep(torch.exp(0.4 * torch.randn(len(i[s]), 1, 1, device=dev, generator=g)))  # un tissu tendu ou froissé, un moulage plus ou moins marqué
        I.append(eclairer(t, rep(v[s]), rep(l[s]), rep(r[s])))
    for q, k in enumerate(choix_btf.repeat_interleave(par_matiere).tolist()):
        I.append(mesurees.photos(k, v[len(i) + q], l[len(i) + q], g))
    I = photographier(torch.cat(I), rep(v), dev, g)
    X = cartes(I, rep(utile), coupe(len(I), dev, g), rep(v), rep(l))
    num = torch.cat([i, 100_000 + choix_btf.repeat_interleave(par_matiere)])
    doute = torch.zeros(P, P, dtype=torch.bool, device=dev)
    doute[: len(i), : len(i)] = fonds_["douteux"][i][:, i]
    return X, num, doute


def perte(tete, X, num, doute):
    z, w = tete(X)
    Z, c = reunir(z, w, torch.arange(len(num), device=X.device).repeat_interleave(PAQUET), len(num))
    S = cote(Z, c, tete.biais)
    meme, haut = num[:, None] == num[None], torch.triu(torch.ones_like(S, dtype=torch.bool), 1)
    total = 0
    for s, part in ((S, 0.5), (tete.biais - torch.cdist(Z, Z).square(), 0.5)):  # la seconde sans la sûreté : sinon se taire partout suffit à ne jamais se tromper
        a, b = F.softplus(-s[meme & haut]), F.softplus(s[~meme & haut & ~doute])
        dures = b.topk(max(1, len(b) // 20)).values
        total = total + part * (0.5 * a.mean() + 0.35 * b.mean() + 0.15 * dures.mean())
    return total, (S, meme & haut, ~meme & haut & ~doute, c)


def aire(m, d):
    from scipy.stats import rankdata

    r = rankdata(np.concatenate([d, m]))
    return float((r[len(d):].sum() - len(m) * (len(m) + 1) / 2) / (len(m) * len(d)))


@torch.no_grad()
def controler(tete, f, C, btf, permis, permis_btf, dev, tours=12):
    M, O, c = [], [], []
    g = torch.Generator(dev).manual_seed(999)
    for _ in range(tours):
        choix = permis[torch.randperm(len(permis), device=dev, generator=g)[:30]]
        cb = permis_btf[torch.randperm(len(permis_btf), device=dev, generator=g)[:6]]
        _, (S, meme, autre, s) = perte(tete, *lot(f, C, btf, choix, cb, dev, g))
        M.append(S[meme]), O.append(S[autre]), c.append(s)
    M, O = torch.cat(M).cpu().numpy(), torch.cat(O).cpu().numpy()
    return {"perte": float(0.5 * np.logaddexp(0, -M).mean() + 0.5 * np.logaddexp(0, O).mean()), "aire": aire(M, O), "meme": float(M.mean()), "autre": float(O.mean()), "surete": float(torch.cat(c).mean())}


def apprendre(a):
    dev = a.dev
    torch.manual_seed(a.graine)
    g = torch.Generator(dev).manual_seed(a.graine)
    f = torch.load(a.fonds, weights_only=False)
    C, f["douteux"] = f["cartes"].to(dev), f["douteux"].to(dev)
    btf = Mesurees(f["btf"], a.btf, dev)
    cb = torch.tensor([int(n[-2:]) >= 11 for n in f["btf"]], device=dev)
    permis, controle = ((x.nonzero()[:, 0]).to(dev) for x in (~f["controle"], f["controle"]))
    tete = Lecteur(reflet=not a.sans_reflet).to(dev)
    opt = torch.optim.AdamW(tete.parameters(), a.taux, weight_decay=0.02)
    moyenne = {k: x.detach().clone() for k, x in tete.state_dict().items()}
    t0, cumul, journal = time.time(), [], []
    for pas in range(1, a.pas + 1):
        for q in opt.param_groups:
            q["lr"] = a.taux * min(pas / 200, 0.5 * (1 + math.cos(math.pi * pas / a.pas)))
        choix = permis[torch.randperm(len(permis), device=dev, generator=g)[: a.matieres]]
        i = cb.logical_not().nonzero()[:, 0]
        with torch.no_grad():
            X, num, doute = lot(f, C, btf, choix, i[torch.randperm(len(i), device=dev, generator=g)[: a.matieres // 5]], dev, g)
        l, _ = perte(tete, X, num, doute)
        opt.zero_grad()
        l.backward()
        torch.nn.utils.clip_grad_norm_(tete.parameters(), 1.0)
        opt.step()
        with torch.no_grad():
            for k, x in tete.state_dict().items():
                moyenne[k].lerp_(x, 1 - min(0.998, pas / (pas + 10))) if x.is_floating_point() else moyenne[k].copy_(x)
        cumul.append(l.detach())
        if pas % a.tous_les == 0 or pas == a.pas:
            vifs = {k: x.clone() for k, x in tete.state_dict().items()}
            tete.load_state_dict(moyenne)
            ligne = {"pas": pas, "s": round(time.time() - t0), "apprise": round(float(torch.stack(cumul).mean()), 4), **{k: round(x, 3) for k, x in controler(tete, f, C, btf, controle, cb.nonzero()[:, 0], dev).items()}, "biais": round(float(tete.biais), 2)}
            torch.save({"tete": tete.state_dict(), "reflet": tete.reflet, "options": {k: str(x) for k, x in vars(a).items() if k != "faire"}, "journal": [*journal, ligne]}, a.sortie)
            tete.load_state_dict(vifs)
            journal.append(ligne)
            cumul = []
            print(json.dumps(ligne), flush=True)


# ------------------------------------------------------------------------------------------------ lire de vraies photos


def charger(chemin, dev="cpu"):
    e = torch.load(chemin, map_location="cpu", weights_only=False)
    t = Lecteur(reflet=e["reflet"])
    t.load_state_dict(e["tete"])
    return t.eval().to(dev)


@torch.no_grad()
def redresser(I, ok, pur, l, v, J):
    """Des fenêtres de `labo.fenetres` [m, L, C, C] à celles du réseau : le plan tangent, un point tous les `MM`. Rend les arguments de `cartes`."""
    m, L, C = I.shape[0], I.shape[1], I.shape[-1]
    s = (torch.arange(N, device=I.device) - (N - 1) / 2) * MM
    y, x = torch.meshgrid(s, s, indexing="ij")
    p = torch.einsum("mij,gj->mgi", torch.linalg.inv(J), torch.stack([x, y], -1).view(-1, 2)) + (C - 1) / 2
    grille = ((2 * p + 1) / C - 1).view(m, N, N, 2)
    lire = lambda t: F.grid_sample(t, grille, mode="bilinear", padding_mode="zeros", align_corners=False)
    bon = (ok & pur[:, None]).float().sum((2, 3)) >= 0.9 * pur.float().sum((1, 2))[:, None]
    px = pur & (ok | ~bon[..., None, None]).all(1)
    M = lire(px[:, None].float())[:, 0]
    plein = lire((I * px[:, None]).float()) / M.clamp_min(0.5)[:, None]
    return plein, bon, M > 0.95, v, l


@torch.no_grad()
def decrire_fenetres(tetes, I, ok, pur, l, v, J, bloc=256):
    """(z [m, têtes, D], poids [m, têtes]) de fenêtres de vraies photos, en tableaux. `I` [m, L, C, C], une clarté par pixel. Une fenêtre avec moins de dix lampes ou de soixante points n'a pas de poids."""
    dev = next(tetes[0].parameters()).device
    Z, W = [], []
    for a in range(0, len(I), bloc):
        t = lambda x, d=torch.float32: torch.as_tensor(np.asarray(x[a:a + bloc]), dtype=d, device=dev)
        r = redresser(t(I), t(ok, torch.bool), t(pur, torch.bool), t(l), t(v), t(J))
        X = cartes(*r).nan_to_num(0)  # une fenêtre vide n'a ni clarté ni pentes : son poids est nul juste après
        su = (r[1].sum(1) >= 10) & (r[2].sum((1, 2)) >= 60)
        zw = [h(X) for h in tetes]
        Z.append(torch.stack([z for z, _ in zw], 1).cpu()), W.append((torch.stack([w for _, w in zw], 1) * su[:, None]).cpu())
    return torch.cat(Z).numpy(), torch.cat(W).numpy()


def decrire(a):
    """La cote entre les pièces d'un objet (`cote` [K, K], moyenne des têtes) et sa sûreté (`sure`), sans vérité."""
    from labo.fenetres import Pieces

    T = [charger(x, a.dev) for x in a.tetes]
    a.sortie.mkdir(parents=True, exist_ok=True)
    for o in a.objets:
        p = Pieces(a.fenetres / f"{o}.npz")
        z, w = zip(*(decrire_fenetres(T, *b) for b in p.blocs()))
        z, w, m = torch.from_numpy(np.concatenate(z)), torch.from_numpy(np.concatenate(w)), torch.from_numpy(p.m.astype(np.int64))
        C, S = 0, 0
        for k, t in enumerate(T):
            Z, c = reunir(z[:, k], w[:, k], m, p.combien)
            C = C + (float(t.biais) - torch.cdist(Z, Z).square()) / len(T)
            S = S + c[:, None] * c[None] / len(T)
        np.savez(a.sortie / f"{o}.npz", cote=C.numpy().astype(np.float32), sure=S.numpy().astype(np.float32), pieces=p.pieces, z=z.numpy().astype(np.float16), w=w.numpy().astype(np.float32), m=p.m)
        print(f"{o:18s} {float((w.mean(1) > 0.1).float().mean()):.0%} de fenêtres lues, sûreté médiane d'une pièce {float(S.diagonal().median()):.2f}", flush=True)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    b = s.add_parser("fonds")
    b.add_argument("sortie", type=Path)
    b.add_argument("--btf", type=Path, default=Path.home() / "s/btf")
    b.add_argument("--banque", type=Path, default=Path.home() / "s/banque")
    b.add_argument("--simulees", type=int, default=500)
    b.add_argument("--fils", type=int, default=6)
    b.set_defaults(faire=fonds)
    b = s.add_parser("apprendre")
    b.add_argument("sortie", type=Path)
    b.add_argument("--fonds", type=Path, required=True)
    b.add_argument("--btf", type=Path, default=Path.home() / "s/btf")
    b.add_argument("--pas", type=int, default=4000)
    b.add_argument("--matieres", type=int, default=40)
    b.add_argument("--taux", type=float, default=1e-3)
    b.add_argument("--graine", type=int, default=1)
    b.add_argument("--sans_reflet", action="store_true", help="témoin : les pentes seules, comme la trame")
    b.add_argument("--tous_les", type=int, default=250)
    b.add_argument("--dev", default="cuda")
    b.set_defaults(faire=apprendre)
    b = s.add_parser("decrire")
    b.add_argument("fenetres", type=Path)
    b.add_argument("sortie", type=Path)
    b.add_argument("--tetes", type=Path, nargs="+", required=True)
    b.add_argument("--objets", type=lambda x: x.split(","), required=True)
    b.add_argument("--dev", default="cuda")
    b.set_defaults(faire=decrire)
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()
