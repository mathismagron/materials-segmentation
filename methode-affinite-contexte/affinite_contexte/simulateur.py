"""Scènes procédurales rendues à la volée sur GPU, au format `Lot` des vraies données, avec leur vérité.

Tout est tiré au hasard, dispositif compris (P8) : forme, caméras, nombre et place des LED, découpage en matériaux,
couleurs, usure, micro-relief. Aucune scène, aucun matériau ni aucun maillage du banc de synthèse n'est repris.

La géométrie et les ombres (`Decor`) coûtent cher et se gardent. L'habillage (`habiller`) se retire à chaque usage.
"""

import math
import random
from dataclasses import dataclass
from types import SimpleNamespace

import torch
import torch.nn.functional as F

from .calibration import echelle_rvb
from .descripteurs import F0, PAS_REBOND, Lot, eclairement, etaler, lisser, normer
from .geometrie_sim import Forme, _interp, rotation



# ------------------------------------------------------------------------------------------------ géométrie, une fois

@dataclass
class Decor:
    forme: Forme
    lot: Lot            # sans mesures
    piece: torch.Tensor     # [Np]
    lum: torch.Tensor       # [Nc, V, L] LED vue par la cellule
    vis: torch.Tensor       # [Nc, V]
    cases: torch.Tensor     # [Ng] case du point de rebond dans la grille grossière
    hit_g: torch.Tensor     # [Ng, S] touche
    P_g: torch.Tensor       # [Ng, S, 3]
    N_g: torch.Tensor       # [Ng, S, 3]
    piece_g: torch.Tensor   # [Ng, S]
    lum_g: torch.Tensor     # [Ng, S, V, L] LED vue par le point touché
    cel_g: torch.Tensor     # [Ng, S] cellule de la vue de référence qui montre ce point, -1 sinon
    sol_g: torch.Tensor     # [Ng, S] le rayon atteint le support posé sous l'objet, que l'extraction ne connaît pas
    Ng_donnee: torch.Tensor = None  # [Np, 3] normale du maillage donné, si elle diffère de celle qui fait l'image


def _direction(alea, dev, bas, haut):
    e, a = math.radians(alea.uniform(bas, haut)), alea.uniform(0, 2 * math.pi)
    return torch.tensor([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)], device=dev)


def _regard(centre):
    """Axes x (droite), y (bas), z (avant) d'une caméra placée en `centre` qui vise l'origine, en colonnes."""
    z = normer(-centre)
    x = normer(torch.linalg.cross(z, torch.tensor([0.0, 0.0, 1.0], device=centre.device)))
    return torch.stack([x, torch.linalg.cross(z, x), z], 1)


def _dispositif(alea, g, dev, dist, leds_max):
    """LED dans le repère de la caméra : anneaux, disque ou calotte, de dimensions quelconques."""
    n = alea.randint(14, leds_max)
    genre = alea.choices(["anneaux", "disque", "calotte"], [0.55, 0.25, 0.2])[0]
    phi = 2 * math.pi * torch.rand(n, generator=g, device=dev)
    if genre == "anneaux":
        k = alea.randint(2, 4)
        angles = sorted(alea.uniform(8, 58) for _ in range(k))
        i = torch.arange(n, device=dev) % k
        t = torch.tensor(angles, device=dev)[i]
        phi = 2 * math.pi * (torch.arange(n, device=dev) // k) / math.ceil(n / k) + i * alea.uniform(0, 1)
    elif genre == "disque":
        t = alea.uniform(35, 60) * torch.rand(n, generator=g, device=dev).sqrt()
    else:
        t = alea.uniform(60, 85) * torch.rand(n, generator=g, device=dev).sqrt()
    t = torch.deg2rad(t)
    d = dist * alea.uniform(0.75, 1.3) * (1 + 0.08 * torch.randn(n, generator=g, device=dev))
    vers = torch.stack([t.sin() * phi.cos(), t.sin() * phi.sin(), -t.cos()], 1)
    pos = torch.tensor([0.0, 0.0, dist], device=dev) + d[:, None] * vers
    axe = normer(-vers + 0.1 * torch.randn(n, 3, generator=g, device=dev))
    mu = torch.full((n,), alea.choice([0.0, 1.0, 1.0, 1.0, 2.0]), device=dev)
    I0 = d**2 * 0.07 * alea.uniform(0.7, 1.4) * torch.exp(0.12 * torch.randn(n, generator=g, device=dev))
    return pos, axe, mu, I0


@torch.no_grad()
def creer_decor(graine, dev="cpu", R=176, n_vues=8, leds_max=36, secondaires=24, forme_fixe=None, essais_max=10**6, q_fixe=None):
    """`forme_fixe` : une forme déjà construite (`maillages.py`) au lieu d'une forme tirée au hasard. None si elle ne se
    cadre pas en `essais_max` tirages. `q_fixe` : pixels de relief par côté de cellule (1 ou 2 au hasard sinon)."""
    alea = random.Random(graine)
    g = torch.Generator(dev).manual_seed(graine)
    for essai in range(essais_max + 1):
        if essai == essais_max:
            return None
        forme = forme_fixe or Forme(alea, g, dev)
        q = alea.choice([1, 1, 2, 2, 2])
        q = q_fixe or q
        dist = alea.uniform(450, 1000) + forme.taille
        C = [dist * _direction(alea, dev, 8, 72)]
        ref = normer(C[0])
        while len(C) < n_vues:
            c = _direction(alea, dev, 8, 75)
            a = math.degrees(math.acos(max(-1.0, min(1.0, float(c @ ref)))))
            if 10 < a < 85:
                C.append(dist * alea.uniform(0.95, 1.05) * c)
        C = torch.stack(C)
        axes = _regard(C[0])
        # Cadrage : tracé grossier, puis fenêtre ajustée à la silhouette
        demi = 1.02 * forme.rayon / dist
        u = torch.linspace(-demi, demi, 72, device=dev)
        yy, xx = torch.meshgrid(u, u, indexing="ij")
        d = normer(torch.stack([xx, yy, torch.ones_like(xx)], -1).reshape(-1, 3) @ axes.T)
        touche = torch.isfinite(forme.tracer(C[0].expand_as(d), d, d.new_full((len(d),), 2 * dist)))
        if touche.sum() < 150:
            continue
        x, y = xx.reshape(-1)[touche], yy.reshape(-1)[touche]
        cote = float(torch.maximum(x.max() - x.min(), y.max() - y.min())) * alea.uniform(1.04, 1.35) + 2 * demi / 72
        mx, my = float(x.max() + x.min()) / 2, float(y.max() + y.min()) / 2
        n = R * q
        u = (torch.arange(n, device=dev) + 0.5) / n - 0.5
        yy, xx = torch.meshgrid(my + cote * u, mx + cote * u, indexing="ij")
        d = normer(torch.stack([xx, yy, torch.ones_like(xx)], -1).reshape(-1, 3) @ axes.T)
        t, contact = forme.toucher(C[0].expand_as(d), d, d.new_full((len(d),), 2 * dist))
        px = torch.nonzero(torch.isfinite(t))[:, 0]
        if len(px) >= 0.06 * n * n:
            break
    P = C[0] + d[px] * t[px, None]
    contact = None if contact is None else contact[px]
    N = forme.normales(P, contact)
    dos = (N * d[px]).sum(-1, keepdim=True) > 0
    N = torch.where(dos, -N, N)
    Ng_donnee = None
    if contact is not None:  # maillage : l'image est lissée entre les sommets, l'extraction lit la normale de la face
        Ng_donnee = forme.normales_faces(contact)
        Ng_donnee = torch.where((Ng_donnee * d[px]).sum(-1, keepdim=True) > 0, -Ng_donnee, Ng_donnee)
        N = torch.where((N * Ng_donnee).sum(-1, keepdim=True) < 0, -N, N)
    piece = forme.piece(P, contact)
    py, pxx = px // n, px % n
    brut = (py // q) * R + pxx // q
    grille, cellule = brut.unique(return_inverse=True)
    rep = torch.zeros(len(grille), dtype=torch.long, device=dev)
    rep[cellule] = torch.arange(len(px), device=dev)

    # Dispositif : fixé à la caméra comme un dôme, ou fixe dans la pièce
    pos, axe, mu, I0 = _dispositif(alea, g, dev, dist, leds_max)
    fixe = alea.random() < 0.15
    Lp, La = [], []
    for v in range(n_vues):
        A = _regard(C[0] if fixe else C[v])
        Lp.append((C[0] if fixe else C[v]) + pos @ A.T)
        La.append(axe @ A.T)
    Lp, La = torch.stack(Lp), torch.stack(La)

    sol = float(P[:, 2].min()) - alea.uniform(0, 3)
    pas = float(cote * dist / n)
    lot = Lot(H=R, W=R, q=q, pas=pas, px=px, cellule=cellule, grille=grille, rep=rep, P=P, Ng=N, Y=None, ok=None,
              Ya=None, oka=None, C=C, Lp=Lp, La=La, mu=mu, I0=I0, axes=axes, cases=None, recu=None, ferme=None, touchees=None)

    def projeter(q_):
        c = (q_ - C[0]) @ axes
        return (((c[:, 0] / c[:, 2].clamp_min(1) - mx) / cote + 0.5) * R).floor().long(), (((c[:, 1] / c[:, 2].clamp_min(1) - my) / cote + 0.5) * R).floor().long()

    return finir_decor(forme, lot, piece, Ng_donnee, g, graine, sol, secondaires, projeter, 5 * cote * dist / R)


def finir_decor(forme, lot, piece, Ng_donnee, g, graine, sol, secondaires, projeter, loin_mm, rayon_sol=None):
    """LED vues par chaque cellule et points de rebond, pour des pixels, des caméras et un dispositif déjà connus. Sert aussi à refaire une scène donnée."""
    P, N, C, Lp, La, mu, rep, grille, R = lot.P, lot.Ng, lot.C, lot.Lp, lot.La, lot.mu, lot.rep, lot.grille, lot.W
    n_vues, dev = len(C), P.device
    Pc, Nc = P[rep], N[rep]
    depart = Pc + 0.35 * Nc
    vis = torch.ones(len(Pc), n_vues, dtype=torch.bool, device=dev)
    lum = torch.zeros(len(Pc), n_vues, len(mu), dtype=torch.bool, device=dev)
    # Un seul lancer pour toutes les vues, puis un seul pour toutes les LED
    c = C[None, 1:] - Pc[:, None]
    r = c.norm(dim=-1)
    c = c / r[..., None]
    i, v = torch.nonzero((c * Nc[:, None]).sum(-1) > 0.05, as_tuple=True)
    vis[:, 1:] = False
    vis[i, v + 1] = ~torch.isfinite(forme.tracer(depart[i], c[i, v], r[i, v], 40, 0.03))
    i, v = torch.nonzero(vis, as_tuple=True)
    l = Lp[v] - Pc[i, None]
    r = l.norm(dim=-1)
    l = l / r[..., None]
    a, b = torch.nonzero(((l * Nc[i, None]).sum(-1) > 0.02) & (Lp[v][..., 2] > sol), as_tuple=True)
    libre = ~torch.isfinite(forme.tracer(depart[i[a]], l[a, b], r[a, b], 40, 0.03))
    lum[i[a], v[a], b] = libre

    # Points de rebond : un par bloc de PAS_REBOND x PAS_REBOND cellules, directions en cosinus
    cases = (grille // R // PAS_REBOND) * math.ceil(R / PAS_REBOND) + grille % R // PAS_REBOND
    ug, grossier = cases.unique(return_inverse=True)
    rep_g = torch.zeros(len(ug), dtype=torch.long, device=dev)
    rep_g[grossier] = torch.arange(len(grille), device=dev)
    ng = Nc[rep_g]
    alt = normer(torch.randn(len(ug), secondaires, 3, generator=g, device=dev))
    dir_g = normer(ng[:, None] + 0.999 * alt).reshape(-1, 3)
    o = (Pc[rep_g] + 0.35 * ng)[:, None].expand(-1, secondaires, 3).reshape(-1, 3)
    tg, contact_g = forme.toucher(o, dir_g, o.new_full((len(o),), 1e4), 40, 0.05)
    hit = torch.isfinite(tg)
    # Support : un disque horizontal sous l'objet, atteint par les rayons descendants qui ne rencontrent rien d'autre
    P_sol = o + dir_g * ((sol - o[:, 2]) / dir_g[:, 2].clamp(max=-0.02))[:, None]
    if rayon_sol is None:
        rayon_sol = forme.taille * random.Random(graine + 0.5).uniform(1.2, 6)
    au_sol = ~hit & (dir_g[:, 2] < -0.02) & (P_sol[:, :2].norm(dim=-1) < rayon_sol)
    P_g, N_g, piece_g = torch.zeros_like(o), torch.zeros_like(o), torch.zeros(len(o), dtype=torch.long, device=dev)
    lum_g = torch.zeros(len(o), n_vues * len(mu), dtype=torch.bool, device=dev)
    if hit.any():
        i = torch.nonzero(hit)[:, 0]
        P_g[i] = o[i] + dir_g[i] * tg[i, None]
        ci = None if contact_g is None else contact_g[i]
        ni = forme.normales(P_g[i], ci)
        N_g[i] = torch.where((ni * dir_g[i]).sum(-1, keepdim=True) > 0, -ni, ni)
        piece_g[i] = forme.piece(P_g[i], ci)
    if (hit | au_sol).any():
        P_g = torch.where(au_sol[:, None], P_sol, P_g)
        N_g[au_sol] = torch.tensor([0.0, 0.0, 1.0], device=dev)
        i = torch.nonzero(hit | au_sol)[:, 0]
        sources = Lp.reshape(-1, 3)
        l = sources[None] - P_g[i, None]
        r = l.norm(dim=-1)
        l = l / r[..., None]
        a, b = torch.nonzero(((l * N_g[i, None]).sum(-1) > 0.02) & (sources[None, :, 2] > sol), as_tuple=True)
        libre = ~torch.isfinite(forme.tracer(P_g[i[a]] + 0.35 * N_g[i[a]], l[a, b], r[a, b], 32, 0.04))
        lum_g[i[a], b] = libre
    # Cellule qui montre chaque point touché, comme le fait l'extraction par projection
    u, v = projeter(P_g)
    H = lot.H
    table = torch.full((H * R,), -1, dtype=torch.long, device=dev)
    table[grille] = torch.arange(len(grille), device=dev)
    dedans = hit & (u >= 0) & (u < R) & (v >= 0) & (v < H)
    cel_g = torch.where(dedans, table[(v * R + u).clamp(0, H * R - 1)], -1)
    loin = (Pc[cel_g.clamp_min(0)] - P_g).norm(dim=-1) > loin_mm
    cel_g = torch.where(loin, -1, cel_g)
    forme_g = (len(ug), secondaires)
    lot.cases = ug
    return Decor(forme, lot, piece, lum, vis, ug, hit.view(forme_g), P_g.view(*forme_g, 3), N_g.view(*forme_g, 3),
                 piece_g.view(forme_g), lum_g.view(*forme_g, n_vues, len(mu)), cel_g.view(forme_g),
                 au_sol.view(forme_g), Ng_donnee)


# ------------------------------------------------------------------------------------------------ habillage

class Bruit:
    """Bruit lisse à moyenne nulle et écart-type voisin de 1, défini dans l'espace."""

    def __init__(self, alea, g, dev, longueur, octaves=3, etirement=1.0):
        k, a = [], []
        axe = normer(torch.randn(3, generator=g, device=dev))
        for o in range(octaves):
            v = torch.randn(7, 3, generator=g, device=dev)
            v = v - (1 - 1 / etirement) * (v @ axe)[:, None] * axe
            k.append(v * 2.2**o / longueur * 3.0)
            a.append(torch.full((7,), 0.62**o, device=dev))
        self.k, self.a = torch.cat(k), torch.cat(a)
        self.a = self.a / (self.a**2).sum().div(2).sqrt()
        self.phi = 6.2832 * torch.rand(len(self.a), generator=g, device=dev)

    def __call__(self, P):
        return (torch.cos(P @ self.k.T + self.phi) * self.a).sum(-1)


def _zone(alea, g, dev, decor, pieces=True):
    """Tire une région de l'espace : rend une fonction (points, pièces) -> booléens."""
    s = decor.forme.taille
    P = decor.lot.P
    centre = P[alea.randrange(len(P))]
    n = normer(torch.randn(3, generator=g, device=dev))
    n_pieces = len(decor.forme.pieces)
    genres = ["demi", "bande", "boule", "secteur", "bruit", "pastille", "pave", "raies"]
    poids = [0.17, 0.17, 0.15, 0.1, 0.12, 0.1, 0.15, 0.04]
    if n_pieces > 1 and pieces:
        genres, poids = genres + ["pieces"], poids + [0.9]
    tour = decor.forme.pieces[0]
    if tour[0] == "tour" and tour[3][2]:
        genres, poids = genres + ["interieur"], poids + [4.0]
    genre = alea.choices(genres, poids)[0]
    if genre == "pieces":
        garde = torch.rand(n_pieces, generator=g, device=dev) < alea.uniform(0.15, 0.5)
        garde[alea.randrange(n_pieces)] = True
        return lambda X, i: garde[i]
    if genre == "interieur":
        noeuds, h, coque = tour[3][:3]
        return lambda X, i: (X[..., :2].norm(dim=-1) < _interp(X[..., 2] / h, noeuds) - 0.6 * coque) & (X[..., 2] > 0.6 * coque - h)
    if genre == "demi":
        return lambda X, i: (X - centre) @ n > 0
    if genre == "bande":
        w = math.exp(alea.uniform(math.log(2.5), math.log(max(6.0, 0.6 * s))))
        return lambda X, i: ((X - centre) @ n).abs() < w / 2
    if genre == "boule":
        r = s * alea.uniform(0.15, 0.7)
        return lambda X, i: (X - centre).norm(dim=-1) < r
    if genre == "pastille":
        r = alea.uniform(2.5, 14)
        return lambda X, i: (X - centre).norm(dim=-1) < r
    if genre == "secteur":
        a0, ouverture = alea.uniform(-math.pi, math.pi), alea.uniform(0.4, 3.0)
        return lambda X, i: torch.remainder(torch.atan2(X[..., 1], X[..., 0]) - a0, 2 * math.pi) < ouverture
    if genre == "bruit":
        b, seuil = Bruit(alea, g, dev, s * alea.uniform(0.6, 2.0), 1), alea.uniform(-0.3, 0.9)
        return lambda X, i: b(X) > seuil
    R = rotation(g, dev)
    if genre == "pave":
        a = s * torch.tensor([alea.uniform(0.08, 0.6) for _ in range(3)], device=dev)
        return lambda X, i: (((X - centre) @ R).abs() < a).all(-1)
    pas, part = alea.uniform(6, 40), alea.uniform(0.2, 0.7)
    return lambda X, i: torch.remainder((X - centre) @ n, pas) < part * pas


def _couleur(alea, sombre=0.25):
    lum = math.exp(alea.uniform(math.log(0.02), math.log(0.12))) if alea.random() < sombre else alea.uniform(0.1, 0.9)
    if alea.random() < 0.3:
        c = [1 + alea.uniform(-0.06, 0.06) for _ in range(3)]
    else:
        import colorsys

        c = [x + 0.03 for x in colorsys.hsv_to_rgb(alea.random(), alea.uniform(0.15, 0.95), 1.0)]
    m = sum(c) / 3
    return [min(0.95, lum * x / m) for x in c]


METAUX = [(0.56, 0.57, 0.58), (0.91, 0.92, 0.92), (0.95, 0.64, 0.54), (1.0, 0.78, 0.34), (0.89, 0.79, 0.45),
          (0.55, 0.55, 0.55), (0.66, 0.61, 0.53), (0.4, 0.4, 0.41), (0.2, 0.2, 0.21), (0.75, 0.62, 0.45)]


def _relief(alea):
    """Genre, période (mm), pente quadratique moyenne, assombrissement des creux."""
    genre = alea.choice(["toile", "serge", "bosses", "bosses", "cuir", "maille", "cotes", "damier", "damier", "damier", "trous",
                         "stries"])
    grand = genre == "damier" or alea.random() < 0.1
    periode = math.exp(alea.uniform(math.log(3), math.log(15)) if grand else alea.uniform(math.log(0.6), math.log(4.5)))
    return genre, periode, math.exp(alea.uniform(math.log(0.025), math.log(0.5))), alea.uniform(0, 0.5)


def _materiau(alea, tissu=False, propre=False):
    m = {"metal": alea.random() < (0.05 if tissu else 0.12 if propre else 0.3), "aniso": 0.0, "sheen": 0.0, "vernis": 0.0, "w2": 0.0, "sigma": 0.0, "enveloppe": 0.0}
    if m["metal"]:
        c = alea.choice(METAUX)
        k = math.exp(alea.uniform(math.log(0.18), math.log(1.05)))  # du métal terne ou oxydé au métal poli
        m["f0"] = [min(0.98, max(0.04, k * x * alea.uniform(0.95, 1.05))) for x in c]
        r = alea.uniform(0.1, 0.6)
        m["aniso"] = alea.uniform(0.2, 0.8) if alea.random() < 0.25 else 0.0
        # Métal brut de fonderie, sablé ou oxydé : une part de la lumière repart dans toutes les directions
        m["fond"] = alea.choice([0.0, 0.0, 0.0, alea.uniform(0, 0.05), alea.uniform(0.05, 0.4), alea.uniform(0.05, 0.4)])
    else:
        ior = alea.uniform(1.4, 1.62)
        m["f0"] = [((ior - 1) / (ior + 1)) ** 2] * 3
        r = alea.uniform(0.35, 0.95) if tissu else alea.uniform(0.05, 0.95)
        if r > 0.25:
            m["sigma"] = alea.choice([0.0, alea.uniform(0.1, 0.9), alea.uniform(0.1, 0.9)])
        if r > 0.4 and alea.random() < (0.45 if tissu else 0.25):
            m["sheen"] = alea.uniform(0.1, 0.6)
        if r > 0.3 and alea.random() < 0.08:
            m["vernis"] = alea.uniform(0.5, 1.0)
        if alea.random() < 0.1:
            m["enveloppe"] = alea.uniform(0.03, 0.2)
        m["fond"] = 1.0
    m["alpha"] = max(r * r, 0.003)
    # Deux lobes : fréquent sur les métaux réels (Ngan et al., https://merl.com/publications/docs/TR2005-151.pdf)
    if alea.random() < (0.5 if m["metal"] else 0.25):
        m["w2"], m["alpha2"] = alea.uniform(0.15, 0.6), min(1.0, m["alpha"] * alea.uniform(2, 6))
    m.setdefault("alpha2", m["alpha"])
    # Micro-relief : genre, période (mm), pente quadratique moyenne
    m["relief"] = _relief(alea) if alea.random() < (0.85 if tissu else 0.3 if m["metal"] else 0.5 if r > 0.35 else 0.35) else None
    m["grain"] = math.exp(alea.uniform(math.log(0.01), math.log(0.1))) if alea.random() < (0.5 if m["metal"] else 0.15) else 0.0
    m["usure"] = alea.uniform(0.1, 1.0) if alea.random() < (0.7 if m["metal"] else 0.45) else 0.0
    m["finition"] = alea.uniform(0.1, 0.45) if m["metal"] and alea.random() < 0.5 else 0.0  # poli différent selon la pièce
    if propre:
        m.update(usure=0.0, grain=0.0, finition=0.0, enveloppe=0.0)
        if alea.random() < 0.75:
            m["relief"] = None
    return m


def _resolu(m, pas):
    """Part des pentes du relief que l'image résout. Le reste ne fait qu'élargir le reflet."""
    return min(1.0, max(0.0, (m["relief"][1] / pas - 1) / 2)) if m["relief"] else 0.0


def _profil(m, pas):
    """Profil du reflet en échelle logarithmique, à quelques angles, pour juger si deux matériaux se distinguent."""
    s = []
    if m["relief"]:
        fin = m["relief"][2] ** 2 * (1 - _resolu(m, pas) ** 2)
        m = dict(m, alpha=min(1.0, math.sqrt(m["alpha"] ** 2 + fin)), alpha2=min(1.0, math.sqrt(m["alpha2"] ** 2 + fin)))
    for t in (0, 3, 6, 10, 15, 21, 28, 38):
        c2 = math.cos(math.radians(t)) ** 2
        D = lambda a: a * a / (math.pi * (c2 * (a * a - 1) + 1) ** 2)
        d = (1 - m["w2"]) * D(m["alpha"]) + m["w2"] * D(m["alpha2"])
        d = d + m["vernis"] * 0.04 / m["f0"][1] * D(0.004)
        s.append(math.log1p(sum(m["f0"]) / 3 / F0 * min(d, 400)))
    return s


ANGLES = (0, 3, 6, 10, 15, 21, 28, 38)


N_REFLECTANCE = len(ANGLES) + 5


def reflectance(alpha, alpha2, w2, vernis, f0, fin, pente, lustre):
    """Réflectance de surface point par point : reflet à huit angles dans l'unité de `_profil`, teinte du reflet sur trois couleurs, relief visible, lustre.

    `fin` : variance de pente du relief que l'image ne résout pas. Elle élargit le reflet. `pente` : pente du relief qu'elle résout."""
    a1, a2 = (alpha**2 + fin).sqrt().clamp(max=1.0), (alpha2**2 + fin).sqrt().clamp(max=1.0)
    s, moy = [], f0.mean(1)
    for t in ANGLES:
        c2 = math.cos(math.radians(t)) ** 2
        D = lambda a: a * a / (math.pi * (c2 * (a * a - 1) + 1) ** 2)
        d = (1 - w2) * D(a1) + w2 * D(a2) + vernis * 0.04 / f0[:, 1] * D(torch.full_like(a1, 0.004))
        s.append(torch.log1p(moy / F0 * d.clamp(max=400)))
    teinte = torch.log(f0.clamp_min(1e-3))
    return torch.cat([torch.stack(s, 1), teinte - teinte.mean(1, keepdim=True), torch.log1p(20 * pente)[:, None], 3 * lustre[:, None]], 1)


def distincts(a, b, pas):
    """Vrai si les images à `pas` mm par pixel permettent en principe de séparer les deux matériaux."""
    if a["metal"] != b["metal"]:
        f, g = (a, b) if a["metal"] else (b, a)
        if sum(f["f0"]) > 6 * sum(g["f0"]):
            return True
    if a["metal"]:
        la, lb = sum(a["f0"]), sum(b["f0"])
        teinte = max(abs(x / la - y / lb) for x, y in zip(a["f0"], b["f0"]))
        if teinte > 0.045 or max(la / lb, lb / la) > 1.9:
            return True
    pa, pb = (m["relief"][2] * _resolu(m, pas) if m["relief"] else 0.0 for m in (a, b))  # pentes visibles
    if max(pa, pb) > 0.05:
        if min(pa, pb) < 0.02 or max(pa, pb) > 3 * min(pa, pb):
            return True
        ra, rb = a["relief"], b["relief"]
        if min(pa, pb) > 0.05 and (ra[0] != rb[0] or max(ra[1] / rb[1], rb[1] / ra[1]) > 1.7):
            return True
    if abs(a["sheen"] - b["sheen"]) > 0.35:
        return True
    # Un même métal se trouve poli par endroits et mat ailleurs : il en faut plus pour parler de deux métaux
    ecart = max(abs(x - y) for x, y in zip(_profil(a, pas), _profil(b, pas)))
    return ecart > (1.5 if a["metal"] and b["metal"] else 0.6)


class Relief:
    """Champ de hauteur en mm dans un plan (u, v), par genre."""

    def __init__(self, genre, periode, pente, g, dev):
        self.genre, self.p, self.fibres = genre, periode, float(periode > 3)
        a = 6.2832 * torch.rand(24, generator=g, device=dev)
        f = 6.2832 / periode * (0.6 + 0.8 * torch.rand(24, generator=g, device=dev))
        if genre == "stries":
            a = a * 0.03
        self.k = torch.stack([f * a.cos(), f * a.sin()], 1)
        self.phi = 6.2832 * torch.rand(24, generator=g, device=dev)
        t = 6.2832 * torch.rand(1, generator=g, device=dev)
        self.R = torch.stack([torch.cat([t.cos(), -t.sin()]), torch.cat([t.sin(), t.cos()])])
        self.a = 1.0
        x = 40 * periode * torch.rand(4000, 2, generator=g, device=dev)
        d = self.pentes(x, 0.02 * periode)
        self.a = pente / float((d**2).sum(-1).mean().sqrt().clamp_min(1e-6))

    def hauteur(self, x):
        p, c = self.p, math.pi
        if self.genre in ("bosses", "cuir", "stries"):
            h = torch.cos(x @ self.k.T + self.phi).sum(-1) / 24**0.5
            return self.a * (h if self.genre != "cuir" else -torch.exp(-3 * h.abs()))
        y = x @ self.R
        u, v = y[..., 0] / p, y[..., 1] / p
        if self.genre == "toile":
            s = torch.cos(c * u) * torch.cos(c * v)
            h = torch.maximum((c * u).sin().abs() * (0.6 + s), (c * v).sin().abs() * (0.6 - s))
        elif self.genre == "maille":
            h = (c * u).sin().abs() * (0.7 + 0.3 * torch.cos(2 * c * v + 2 * (c * u).sin().abs()))
        elif self.genre == "cotes":
            h = torch.cos(2 * c * u)
        elif self.genre in ("damier", "serge"):  # mèches croisées, bombées, avec leurs fibres
            sens = torch.remainder(u.floor() + v.floor(), 2) < 1 if self.genre == "damier" else \
                torch.remainder(u.floor() + v.floor(), 4) < 2
            fibres = 0.02 * self.fibres
            h = torch.where(sens, (c * u).sin().abs() + fibres * torch.cos(44 * u),
                            (c * v).sin().abs() + fibres * torch.cos(44 * v))
        else:
            fu, fv = torch.remainder(u, 1) - 0.5, torch.remainder(v, 1) - 0.5
            h = -torch.exp(-14 * (fu * fu + fv * fv))
        return self.a * h * p

    def pentes(self, x, e):
        h = self.hauteur(x)
        du, dv = x.new_tensor([e, 0.0]), x.new_tensor([0.0, e])
        return torch.stack([(self.hauteur(x + du) - h) / e, (self.hauteur(x + dv) - h) / e], -1)


def _brdf(n, v, l, mat, rho, f0, tangente):
    """Réflectance fois cosinus [N, L, 3]. `mat` : dictionnaire de tenseurs [N]."""
    nl = (n[:, None] * l).sum(-1)
    nv = (n * v).sum(-1).clamp_min(0.03)[:, None]
    ecl = nl.clamp_min(0)
    h = normer(l + v[:, None])
    nh = (n[:, None] * h).sum(-1).clamp(0, 1)
    vh = (v[:, None] * h).sum(-1).clamp(0, 1)
    fresnel = (1 - vh) ** 5
    c = lambda k: mat[k][:, None]

    def lobe(a, aniso=None):
        if aniso is None:
            D = a * a / (math.pi * (nh * nh * (a * a - 1) + 1) ** 2)
        else:
            asp = (1 - 0.9 * aniso).sqrt()
            ax, ay = (a / asp).clamp(0.003, 1.5), (a * asp).clamp_min(0.003)
            ht = (h * tangente[:, None]).sum(-1)
            hb = (1 - nh * nh - ht * ht).clamp_min(0)
            D = 1 / (math.pi * ax * ay * ((ht / ax) ** 2 + hb / ay**2 + nh * nh) ** 2)
        g = lambda x: 2 * x / (x + (a * a + (1 - a * a) * x * x).sqrt())
        return D * g(ecl.clamp_min(1e-4)) * g(nv) / (4 * nv)

    s = (1 - c("w2")) * lobe(c("alpha"), c("aniso")) + c("w2") * lobe(c("alpha2"))
    reflet = f0[:, None] + (1 - f0[:, None]) * fresnel[..., None]
    out = s[..., None] * reflet * (nl > 0)[..., None]
    if bool((mat["vernis"] > 0).any()):
        out = out + (c("vernis") * lobe(torch.full_like(nv, 0.004)) * (0.04 + 0.96 * fresnel) * (nl > 0))[..., None]
    # Diffus : Oren-Nayar simplifié, atténué par la transmission
    s2 = c("sigma") ** 2
    A, B = 1 - 0.5 * s2 / (s2 + 0.33), 0.45 * s2 / (s2 + 0.09)
    vl = (v[:, None] * l).sum(-1)
    k = vl - ecl * nv
    k = torch.where(k > 0, k / torch.maximum(ecl, nv).clamp_min(0.05), k)
    env = c("enveloppe")
    d = ((nl + env) / (1 + env) ** 2).clamp_min(0) * (A + B * k) / math.pi
    d = d * (1 - 1.05 * (f0.mean(-1)[:, None] + (1 - f0.mean(-1)[:, None]) * (1 - nv) ** 5).clamp(max=0.9))
    out = out + d[..., None] * rho[:, None]
    if bool((mat["sheen"] > 0).any()):
        sh = (1 - nh * nh).clamp_min(0) ** 1.5 * 0.5 / (4 * (ecl + nv - ecl * nv)).clamp_min(0.05) * ecl
        out = out + (c("sheen") * sh)[..., None]
    return out


def _recolorer(I, alea):
    """Remplace la couleur diffuse par pixel et garde l'excès, avec une transformation tirée au hasard."""
    med = I.median(dim=-2).values
    perm = alea["perm"]
    cible = med[..., perm] * I.new_tensor(alea["gains"])
    lum = med.mean(-1)
    if alea["courbe"]:
        a, b, c = alea["courbe"]
        ref = lum[lum > 1e-4].median() if bool((lum > 1e-4).any()) else lum.new_tensor(0.1)
        cible = cible * (a + b * torch.exp(-c * (lum / ref).clamp(0.05, 8)))[..., None]
    poids = (I.mean(-1).clamp_min(0) / lum.clamp_min(1e-5)[..., None]).clamp(max=1.25)
    return (I + (cible - med)[..., None, :] * poids[..., None]).clamp_min(0)


def _photographier(valeurs, vu, cases, H, W, dy, dx, sigma):
    """Image [N, L, 3] relue `dy`, `dx` pixels plus loin et floutée, sur les seuls points vus de l'objet.

    Un noyau gaussien décentré fait le décalage et le flou à la fois. C'est ce que donne un maillage mal recalé sur la photo.
    """
    x = torch.arange(-3, 4, device=valeurs.device, dtype=torch.float32)
    noyau = lambda d: (k := torch.exp(-0.5 * ((x - d) / sigma) ** 2)) / k.sum()
    n = len(valeurs)
    carte = valeurs.new_zeros(valeurs[0].numel() + 1, H * W)
    carte[:-1, cases] = (valeurs * vu[:, None, None]).reshape(n, -1).T
    carte[-1, cases] = vu.float()
    carte = F.conv2d(carte.view(-1, 1, H, W), noyau(dx).view(1, 1, 1, -1), padding=(0, 3))
    carte = F.conv2d(carte, noyau(dy).view(1, 1, -1, 1), padding=(3, 0)).view(-1, H * W)[:, cases]
    lu = (carte[:-1] / carte[-1:].clamp_min(1e-3)).T.view_as(valeurs)
    return torch.where((vu & (carte[-1] > 0.05))[:, None, None], lu, valeurs)


def tirer_matieres(decor, alea, g, graine, palette_autre=None, par_piece=False):
    """Loi des matières d'une scène : nombre, réflectances, découpage, couleurs, usure, traits et auréoles.

    `matiere(X, i)` rend l'étiquette, la réflectance, la couleur diffuse et F0 de points quelconques. `labo/trace` s'en sert aussi
    pour habiller des scènes rendues par Cycles. L'ordre des tirages fixe chaque scène : ne pas le changer. `par_piece` : une matière par pièce, jamais
    de découpage libre. `peints` et `motifs` sont relus à chaque appel de `matiere` : on peut leur ajouter des zones.
    """
    lot, forme, P = decor.lot, decor.forme, decor.lot.P
    dev, s = P.device, forme.taille

    # Matériaux distincts deux à deux, à une séparabilité minimale près
    K = alea.choices(range(1, 13), [0.22, 0.2, 0.19, 0.14, 0.1, 0.05, 0.03, 0.03, 0.01, 0.01, 0.01, 0.01])[0]
    assemble = alea.random() < 0.1  # assemblage de nombreuses matières mates et texturées : chaussure, sac, vêtement
    if assemble:
        K = alea.randint(5, 14)
    # Un quart de scènes propres, comme en laboratoire : peu de matériaux unis, aucune erreur de calibration
    propre = not assemble and alea.random() < 0.35
    if propre:
        K = alea.choices([1, 2, 3, 4, 5], [0.25, 0.37, 0.22, 0.1, 0.06])[0]
    mats = []
    alea_m = random.Random(f"metaux {graine}")  # à part, pour garder les autres tirages
    while len(mats) < K:
        for _ in range(12):
            m = _materiau(alea, assemble, propre)
            if mats and alea.random() < 0.35:  # paire difficile : un voisin d'un matériau déjà tiré
                m = dict(alea.choice(mats))
                change = alea.random()
                if change < 0.7:
                    r = min(0.95, max(0.05, math.sqrt(m["alpha"]) * alea.choice([alea.uniform(0.3, 0.7), alea.uniform(1.4, 3)])))
                    m["alpha"], m["w2"] = r * r, 0.0
                if change > 0.45:
                    m["relief"] = _relief(alea) if m["relief"] is None or alea.random() < 0.5 else None
            metaux = [x for x in mats if x["metal"]]
            if metaux and alea_m.random() < 0.35:  # même poli, autre teinte : cuivre et laiton, acier et acier bleui
                m = dict(alea_m.choice(metaux))
                c = alea_m.choice(METAUX)
                k = sum(m["f0"]) / sum(c)
                m["f0"] = [min(0.98, max(0.04, k * x)) for x in c]
            if all(distincts(m, x, lot.pas) for x in mats):
                mats.append(m)
                break
        else:
            break
    K = len(mats)

    # Découpage : pièces entières, puis zones peintes les unes sur les autres
    if len(forme.pieces) > 1 and not assemble and (alea.random() < 0.55 or par_piece):
        table = torch.randint(K, (len(forme.pieces),), generator=g, device=dev)
        peints = [(lambda X, i, k=k, t=table: t[i] == k, k) for k in range(1, K)]
        if alea.random() < 0.4:
            peints += [(_zone(alea, g, dev, decor), alea.randrange(K)) for _ in range(alea.randint(1, 2))]
    else:
        peints = [(_zone(alea, g, dev, decor, not assemble), k) for k in range(1, K)]
        peints += [(_zone(alea, g, dev, decor), alea.randrange(K)) for _ in range(alea.choice([0, 0, 1, 2]))]

    def peindre(X, i, zones, depart):
        e = depart.clone() if torch.is_tensor(depart) else torch.full(X.shape[:-1], depart, dtype=torch.long, device=dev)
        for zone, k in zones:
            e = torch.where(zone(X, i), torch.as_tensor(k, device=dev), e)
        return e

    # Couleurs : liées au matériau, indépendantes de lui, ou uniques
    mode = alea.choices(["liee", "libre", "unique"], [0.6, 0.25, 0.15] if assemble else [0.27, 0.43, 0.3])[0]
    palette = [_couleur(alea) for _ in range(K if mode == "liee" else 1)]
    zones_c = []
    if mode == "libre":
        n0 = len(palette)
        palette += [_couleur(alea) for _ in range(alea.randint(1, 4))]
        zones_c = [(_zone(alea, g, dev, decor), alea.randrange(len(palette))) for _ in range(alea.randint(n0, 5))]
    # Chaque face ou chaque pièce peut avoir sa couleur : jouets, briques, objets assemblés
    par_face = None
    if mode == "libre" and alea.random() < 0.45:
        zones_c = []
        par_face = torch.randint(len(palette), (97 * len(forme.pieces) + 97,), generator=g, device=dev)
        if alea.random() < 0.4:
            par_face = par_face[(torch.arange(len(par_face), device=dev) // 97) * 97]
    motifs = []
    if alea.random() < 0.4:  # imprimés, décalcomanies
        for _ in range(alea.randint(1, 3)):
            palette.append(_couleur(alea))
            motifs.append((_zone(alea, g, dev, decor), len(palette) - 1))
    if palette_autre is not None:
        autre = random.Random(palette_autre)
        palette = [_couleur(autre) for _ in palette]
    palette = torch.tensor(palette, device=dev)
    taches = [(Bruit(alea, g, dev, alea.uniform(4, 60), 3, alea.choice([1, 1, 1, 6])), alea.uniform(0.05, 0.45)) for _ in range(2)]
    texture = [not propre and alea.random() < 0.45 for _ in mats]
    choix_t = [alea.randrange(2) for _ in mats]
    usures = [Bruit(alea, g, dev, math.exp(alea.uniform(1.6, 5.0)), 3, alea.choice([1, 1, 1, 5])) for _ in mats]
    reliefs = [Relief(*m["relief"][:3], g, dev) if m["relief"] else None for m in mats]
    direction = normer(torch.randn(3, generator=g, device=dev))
    polis = torch.randn(len(forme.pieces), generator=g, device=dev).clamp(-1.5, 1.5)
    cles = ("alpha", "alpha2", "w2", "sigma", "sheen", "vernis", "aniso", "enveloppe", "fond")
    colonnes = {k: torch.tensor([m[k] for m in mats], dtype=torch.float32, device=dev) for k in cles}
    f0s = torch.tensor([m["f0"] for m in mats], dtype=torch.float32, device=dev)
    metal = torch.tensor([m["metal"] for m in mats], device=dev)

    def matiere(X, i):
        e = peindre(X, i, peints, 0)
        fond = e if mode == "liee" else par_face[forme.faces(X, i)] if par_face is not None else 0
        c = peindre(X, i, motifs, peindre(X, i, zones_c, fond))
        rho = palette[c]
        mat = {k: v[e] for k, v in colonnes.items()}
        f0 = f0s[e]
        for k, m in enumerate(mats):
            ici = e == k
            if not (texture[k] or m["usure"] or m["finition"]) or not bool(ici.any()):
                continue
            if m["finition"]:
                for nom in ("alpha", "alpha2"):
                    mat[nom][ici] = (mat[nom][ici] * torch.exp(1.5 * m["finition"] * polis[i[ici]])).clamp(0.003, 1.0)
                f0[ici] = (f0[ici] * torch.exp(0.5 * m["finition"] * polis[i[ici]])[:, None]).clamp(0.02, 0.98)
            if texture[k]:
                b, a = taches[choix_t[k]]
                f = torch.exp(a * b(X[ici]).clamp(-2.5, 2.5))[:, None]
                rho[ici] = (rho[ici] * f).clamp(0.005, 0.95)
                if m["metal"]:
                    f0[ici] = (f0[ici] * f.clamp(max=1.0)).clamp(0.02, 0.98)
            if m["usure"]:
                r = (m["usure"] * 0.5 * usures[k](X[ici])).clamp(-0.7, 0.7)
                for nom in ("alpha", "alpha2"):
                    mat[nom][ici] = (mat[nom][ici] * torch.exp(2 * r)).clamp(0.003, 1.0)
        rho = rho * mat["fond"][:, None]
        return e, mat, rho, f0

    # Rayures, coutures d'impression, plis : des traits fins qui restent la même matière
    defauts = []
    if alea.random() < 0.4:
        for _ in range(alea.randint(1, 5)):
            c = P[alea.randrange(len(P))]
            d = normer(torch.randn(3, generator=g, device=dev))
            defauts.append((c, d, alea.uniform(0.3, 1.5), alea.uniform(4, 40), alea.uniform(-0.5, 0.5), alea.uniform(-0.4, 0.2),
                            alea.uniform(-0.4, 0.4)))

    def trait(X, defaut):
        c, d, largeur, longueur = defaut[:4]
        return (((X - c) @ d).abs() < largeur / 2) & ((X - c).norm(dim=-1) < longueur)

    sans_defaut = matiere

    def matiere(X, i):
        e, mat, rho, f0 = sans_defaut(X, i)
        for defaut in defauts:
            ici = trait(X, defaut)
            for nom in ("alpha", "alpha2"):
                mat[nom] = torch.where(ici, (mat[nom] * math.exp(2 * defaut[4])).clamp(0.003, 1.0), mat[nom])
            rho = torch.where(ici[..., None], rho * math.exp(defaut[5]), rho)
        return e, mat, rho, f0

    # Auréoles : la même matière luit un peu plus ou un peu moins par endroits (frottement, dépôt). L'écart reste sous le
    # seuil à partir duquel `distincts` accepte deux matériaux
    alea2, aureoles = random.Random(graine + 0.5), []
    if alea2.random() < 0.4:
        for _ in range(alea2.randint(1, 3)):
            aureoles.append((P[alea2.randrange(len(P))], math.exp(alea2.uniform(math.log(3), math.log(35))),
                             math.exp(alea2.uniform(math.log(0.3), math.log(6))), alea2.uniform(-0.45, 0.45),
                             alea2.uniform(-0.15, 0.15)))
    sans_aureole = matiere

    def matiere(X, i):
        e, mat, rho, f0 = sans_aureole(X, i)
        for c, rayon, bord, luit, rugueux in aureoles:
            w = torch.sigmoid((rayon - (X - c).norm(dim=-1)) / bord)
            for nom in ("alpha", "alpha2"):
                mat[nom] = (mat[nom] * torch.exp(rugueux * w)).clamp(0.003, 1.0)
            f0 = (f0 * torch.exp(luit * w)[:, None]).clamp(0.01, 0.98)
        return e, mat, rho, f0

    return SimpleNamespace(mats=mats, propre=propre, matiere=matiere, peindre=peindre, peints=peints, reliefs=reliefs,
                           defauts=defauts, trait=trait, metal=metal, direction=direction, alea2=alea2, motifs=motifs,
                           couleurs=len(palette))


def _par_cellule_moyenne(x, lot):
    n = len(lot.grille)
    return x.new_zeros(n).index_add_(0, lot.cellule, x) / torch.bincount(lot.cellule, minlength=n).clamp_min(1)


def _courbure(lot):
    """Variance de pente due à la courbure de la forme dans un pixel : sur un petit rayon, la normale tourne et le reflet s'élargit (E052)."""
    h, w = lot.H * lot.q, lot.W * lot.q
    carte, m = lot.Ng.new_zeros(3, h * w), lot.Ng.new_zeros(h * w)
    carte[:, lot.px], m[lot.px] = lot.Ng.T, 1
    carte, m = carte.view(3, h, w), m.view(h, w)
    total = torch.zeros_like(m)
    for axe in (0, 1):
        ecart, nombre = torch.zeros_like(m), torch.zeros_like(m)
        for pas in (1, -1):
            v, mv = torch.roll(carte, pas, axe + 1), torch.roll(m, pas, axe) * m
            d = ((v - carte) ** 2).sum(0)
            ici = mv * (d < 0.25)  # au-delà de 29 degrés d'un pixel à l'autre : une arête, pas une courbure
            ecart, nombre = ecart + d * ici, nombre + ici
        total = total + ecart / nombre.clamp_min(1) / 12
    return total.clamp(max=0.05).flatten()[lot.px]  # alpha^2 vaut deux fois la variance par axe, donc la somme des deux


@torch.no_grad()
def habiller(decor, graine, n_vues=None, palette_autre=None, photo=False, p_recolore=0.5, h=None, albedo_sol=None):
    """Rend (Lot complet, étiquettes par pixel [Np], étiquettes par cellule [Nc]).

    `palette_autre` : graine d'autres couleurs diffuses, toutes choses égales par ailleurs (nouveau rendu du même objet).
    `photo` : défauts d'une vraie prise de vue (E022). `p_recolore` : part des scènes recolorées dans l'image.
    `h` : matières déjà posées, au format de `tirer_matieres`. La prise de vue est alors parfaite (ni bruit, ni gain, ni panne) et `albedo_sol` celui du support : c'est la scène
    jumelle d'un rendu de Blender (E076).
    """
    alea = random.Random(graine)
    dev = decor.lot.P.device
    g = torch.Generator(dev).manual_seed(graine)
    lot, forme = decor.lot, decor.forme
    P, piece = lot.P, decor.piece
    V = len(lot.C) if n_vues is None else min(n_vues, len(lot.C))

    ideal = h is not None
    h = h or tirer_matieres(decor, alea, g, graine, palette_autre)
    mats, propre, matiere, peindre, peints = h.mats, h.propre, h.matiere, h.peindre, h.peints
    reliefs, defauts, trait, metal, direction, alea2 = h.reliefs, h.defauts, h.trait, h.metal, h.direction, h.alea2

    k_rvb = torch.tensor(echelle_rvb(), dtype=torch.float32, device=dev)
    n_px, n_c, L = len(P), len(lot.grille), len(lot.mu)
    e_px, mat, rho, f0 = matiere(P, piece)
    e_c = e_px[lot.rep]
    tangente = lambda n: normer(torch.linalg.cross(n, direction.expand_as(n)))

    # Normales vraies avec micro-relief, et variance de pente non résolue pour les cellules
    axe = lot.Ng.abs().argmax(-1)
    autres = torch.tensor([[1, 2], [0, 2], [0, 1]], device=dev)[axe]
    uv = P.gather(1, autres)
    n_vrai = lot.Ng.clone()
    cavite = torch.ones(n_px, device=dev)
    var_pente = torch.zeros(n_c, device=dev)
    var_px = torch.zeros(n_px, device=dev)
    for k, r in enumerate(reliefs):
        if r is None:
            continue
        i = torch.nonzero(e_px == k)[:, 0]
        if not len(i):
            continue
        vu = min(1.0, max(0.0, (r.p / lot.pas - 1) / 2))
        d = r.pentes(uv[i], max(0.5 * lot.pas, 0.05 * r.p)).clamp(-2.5, 2.5) * vu
        var_px[i] = mats[k]["relief"][2] ** 2 * (1 - vu * vu)
        pente = torch.zeros(len(i), 3, device=dev).scatter_(1, autres[i], d)
        n = lot.Ng[i]
        n_vrai[i] = normer(n - (pente - (pente * n).sum(-1, keepdim=True) * n))
        h = r.hauteur(uv[i])
        lo, hi = h.quantile(0.02) if len(h) < 1e6 else h.min(), h.quantile(0.98) if len(h) < 1e6 else h.max()
        cavite[i] = 1 - mats[k]["relief"][3] * ((hi - h) / (hi - lo).clamp_min(1e-6)).clamp(0, 1)
        var_pente[e_c == k] = mats[k]["relief"][2] ** 2

    courbe = _courbure(lot)
    var_px = var_px + courbe
    var_pente = var_pente + _par_cellule_moyenne(courbe, lot) * (lot.q**2 + 1)

    grains = torch.tensor([m["grain"] for m in mats], device=dev)[e_px]  # fonte, sablage : pentes au hasard par pixel
    if bool((grains > 0).any()):
        n_vrai = normer(n_vrai + grains[:, None] * torch.randn(P.shape, generator=g, device=dev))
        var_pente = var_pente + grains[lot.rep] ** 2

    for defaut in defauts:
        ici = trait(P, defaut)
        n_vrai = torch.where(ici[:, None], normer(n_vrai + defaut[6] * defaut[1]), n_vrai)

    # Lumière indirecte : un rebond diffus depuis les points secondaires
    Pg, Ng_ = decor.P_g.reshape(-1, 3), decor.N_g.reshape(-1, 3)
    touche = decor.hit_g.reshape(-1)
    rho_g = torch.zeros_like(Pg)
    if touche.any():
        _, mg, rg, fg = matiere(Pg[touche], decor.piece_g.reshape(-1)[touche])
        rho_g[touche] = rg + 0.6 * fg * metal[peindre(Pg[touche], decor.piece_g.reshape(-1)[touche], peints, 0)][:, None]
    if ideal:
        rho_g[decor.sol_g.reshape(-1)] = albedo_sol or 0.0
    elif alea2.random() < 0.6:  # support gris, du noir mat au clair. Sinon, un fond qui ne renvoie rien
        rho_g[decor.sol_g.reshape(-1)] = math.exp(alea2.uniform(math.log(0.02), math.log(0.6)))
    gain = 1 / (1 - (rho_g.view(*decor.hit_g.shape, 3).mean(1) * 0.7).clamp(max=0.75))
    l, e = eclairement(Pg, lot.Lp[:V].reshape(-1, 3), lot.La[:V].reshape(-1, 3), lot.mu.repeat(V), lot.I0.repeat(V))
    recu = (Ng_[:, None] * l).sum(-1).clamp_min(0) * e * decor.lum_g[:, :, :V].reshape(len(Pg), -1) / math.pi
    n_g, S = decor.hit_g.shape
    # Lumière indirecte par cellule, vue et LED, couleurs comprises : [Nc, V, L, 3]
    ind_c = etaler(((recu[..., None] * rho_g[:, None]).view(n_g, S, V * L, 3).mean(1) * gain[:, None]).view(n_g, V, L, 3),
                   decor.hit_g.float().mean(1), decor.cases, lot.grille, lot.H, lot.W, PAS_REBOND)[0]
    # Ce que l'extraction sait calculer, avec moitié moins de rayons : cellules touchées, et le reste pour un albédo de 1
    cachee = decor.hit_g[:, ::2] & (decor.cel_g[:, ::2] < 0)
    recu_c = (recu.view(n_g, S, V, L)[:, ::2] * cachee[..., None, None]).mean(1)

    # Erreurs de calibration : gain et teinte des LED, échelle du capteur
    gain_led = torch.exp((0.0 if propre else alea.choice([0.0, 0.02, 0.06])) * torch.randn(L, generator=g, device=dev))
    teinte = torch.exp(0.05 * torch.randn(3, generator=g, device=dev) + 0.08 * (alea.random() - 0.5))
    bruit_a, bruit_b = 10 ** alea.uniform(-9.5, -8), 10 ** alea.uniform(-5.6, -4.3)

    def capteur(I, moyenne):
        if ideal:
            return I * k_rvb, (I * k_rvb).amax(-1) < 0.9
        I = I * gain_led[:, None] * teinte * k_rvb
        s2 = (bruit_a + bruit_b * I.clamp_min(0)) / moyenne
        I = (I + s2.sqrt() * torch.randn(I.shape, generator=g, device=dev)).clamp(max=1.0)
        return I, I.amax(-1) < 0.9

    recolor = None
    if alea.random() < p_recolore and not ideal:
        recolor = {"perm": alea.sample(range(3), 3), "gains": [math.exp(alea.uniform(-0.8, 0.65)) for _ in range(3)],
                   "courbe": (alea.uniform(0.35, 0.6), alea.uniform(0.5, 2.5), alea.uniform(1.0, 2.2)) if alea.random() < 0.75 else None}

    # Vue de référence, en pleine résolution
    flou_alpha = lambda a, var: (a * a + var).sqrt().clamp(max=1.0)
    mpx = dict(mat)
    mpx["alpha"], mpx["alpha2"] = flou_alpha(mat["alpha"], var_px + 2e-5), flou_alpha(mat["alpha2"], var_px + 2e-5)
    ok = decor.lum[lot.cellule, 0]
    Y = torch.empty(n_px, L, 3, device=dev)
    sain = torch.empty(n_px, L, dtype=torch.bool, device=dev)
    ind = ind_c[:, 0][lot.cellule]
    vue = normer(lot.C[0] - P)
    for d in range(0, n_px, 60_000):
        t = slice(d, d + 60_000)
        l, e = eclairement(P[t], lot.Lp[0], lot.La[0], lot.mu, lot.I0)
        f = _brdf(n_vrai[t], vue[t], l, {k: x[t] for k, x in mpx.items()}, rho[t], f0[t], tangente(n_vrai[t]))
        I = f * (e * ok[t] * cavite[t, None])[..., None] + ind[t] * (rho[t] + f0[t] * metal[e_px[t], None] * 0.8)[:, None]
        Y[t], sain[t] = capteur(I, 1.0)
    if recolor:
        Y = _recolorer(Y, recolor)
    # Autres vues, par cellule : relief non résolu reporté dans la rugosité, léger décalage de recalage
    Pc = P[lot.rep]
    Ya = torch.zeros(n_c, V - 1, L, 3, device=dev)
    oka = torch.zeros(n_c, V - 1, L, dtype=torch.bool, device=dev)
    if V > 1:
        X = Pc + 0.35 * lot.pas * lot.q * torch.randn(Pc.shape, generator=g, device=dev) * (not ideal)
        _, mc, rc, fc = matiere(X, piece[lot.rep])
        fc = f0[lot.rep]
        for k in ("alpha", "alpha2"):
            mc[k] = flou_alpha(mat[k][lot.rep], var_pente + 2e-5)
        nc = lot.Ng[lot.rep]
        gros = torch.tensor([bool(m["relief"]) and m["relief"][1] > 3 * lot.pas * lot.q for m in mats], device=dev)[e_c]
        nc = torch.where(gros[:, None], n_vrai[lot.rep], nc)
        ci, vi = torch.nonzero(decor.vis[:, 1:V], as_tuple=True)
        for d in range(0, len(ci), 60_000):
            i, v = ci[d:d + 60_000], vi[d:d + 60_000] + 1
            l, e = eclairement(Pc[i], lot.Lp[v], lot.La[v], lot.mu, lot.I0)
            f = _brdf(nc[i], normer(lot.C[v] - Pc[i]), l, {k: x[i] for k, x in mc.items()}, rc[i], fc[i], tangente(nc[i]))
            I = f * (e * decor.lum[i, v])[..., None] + ind_c[i, v] * (rc[i] + fc[i] * metal[e_c[i], None] * 0.8)[:, None]
            I, bon = capteur(I, float(lot.q**2))
            Ya[i, v - 1] = _recolorer(I, recolor) if recolor else I
            oka[i, v - 1] = bon & decor.lum[i, v]
    if photo:  # tirages à part, pour ne pas changer le reste de la scène
        alea3 = random.Random(graine + 0.25)
        decale = alea3.uniform(0.1, 0.7) if alea3.random() < 0.7 else 0.0
        sigma = alea3.uniform(0.4, 0.9) if alea3.random() < 0.6 else 0.35
        voile = math.exp(alea3.uniform(math.log(0.002), math.log(0.03))) if alea3.random() < 0.35 else 0.0
        vers = [2 * math.pi * alea3.random() for _ in range(V)]
        if voile:  # lumière parasite de l'objectif : une petite part de l'image entière, LED par LED
            Y = Y + voile * Y.mean(0, keepdim=True)
            Ya = Ya + voile * Ya.mean(0, keepdim=True) * decor.vis[:, 1:V, None, None]
        if decale or sigma > 0.35:
            Y = _photographier(Y, torch.ones(n_px, dtype=torch.bool, device=dev), lot.px, lot.H * lot.q, lot.W * lot.q,
                               decale * math.sin(vers[0]), decale * math.cos(vers[0]), sigma)
            for v in range(1, V):
                Ya[:, v - 1] = _photographier(Ya[:, v - 1], decor.vis[:, v], lot.grille, lot.H, lot.W,
                                              decale / lot.q * math.sin(vers[v]), decale / lot.q * math.cos(vers[v]),
                                              max(0.35, sigma / lot.q))
    # Drapeaux imparfaits : quelques ombres non signalées, quelques LED en panne
    morte = torch.rand(V, L, generator=g, device=dev) < alea.choice([0.0, 0.0, 0.04, 0.12]) * (not ideal)
    oublie = torch.rand(ok.shape, generator=g, device=dev) < alea.choice([0.0, 0.004]) * (not ideal)
    ok_ref = ((ok | oublie) & sain) & ~morte[0]
    oka &= ~morte[None, 1:]
    # Normale du maillage : exacte, bruitée au pixel, ou légèrement fausse à grande échelle
    Ng = lot.Ng if decor.Ng_donnee is None else decor.Ng_donnee
    erreur = 0.0 if propre or ideal else alea.choice([0.0, 0.0, 0.02, 0.05])
    if erreur:
        lent = torch.stack([Bruit(alea, g, dev, alea.uniform(8, 40), 2)(P) for _ in range(3)], 1)
        Ng = normer(Ng + erreur * (lent + torch.randn(P.shape, generator=g, device=dev)))
    if photo and alea3.random() < 0.35:  # maillage scanné : les arêtes sont un peu arrondies
        Ng = normer(lisser(Ng, lot, alea3.uniform(0.5, 2.0)))
    if alea.random() < 0.3 and not ideal:  # maillage qui porte lui-même le relief
        Ng = normer(Ng + (n_vrai - lot.Ng) * alea.uniform(0.3, 1))
    fin = torch.tensor([m["relief"][2] ** 2 * (1 - _resolu(m, lot.pas) ** 2) if m["relief"] else 0.0 for m in mats], device=dev)[e_c]
    pente = torch.tensor([m["relief"][2] * _resolu(m, lot.pas) if m["relief"] else 0.0 for m in mats], device=dev)[e_c]
    r_ = lot.rep
    vrai = reflectance(mat["alpha"][r_], mat["alpha2"][r_], mat["w2"][r_], mat["vernis"][r_], f0[r_], fin, pente, mat["sheen"][r_])
    sortie = Lot(vrai=vrai, H=lot.H, W=lot.W, q=lot.q, pas=lot.pas, px=lot.px, cellule=lot.cellule, grille=lot.grille, rep=lot.rep,
                 P=P, Ng=Ng, Y=Y / k_rvb, ok=ok_ref, Ya=Ya / k_rvb, oka=oka, C=lot.C[:V], Lp=lot.Lp[:V], La=lot.La[:V],
                 mu=lot.mu, I0=lot.I0, axes=lot.axes, cases=decor.cases,
                 recu=recu_c, ferme=decor.hit_g[:, ::2].float().mean(1), touchees=decor.cel_g[:, ::2])
    return sortie, e_px, e_c
