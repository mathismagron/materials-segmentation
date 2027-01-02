"""Réseau à plusieurs cadres : l'objet entier, des tuiles à pleine résolution et d'autres vues de référence dans un même transformeur.

Un cadre est un raster (`modele.Rasters`) avec, pour chaque cellule, son point et sa normale dans le repère de l'objet. Chaque cadre passe par les
couches de `Reseau`. Après chacune, une couche globale réunit les jetons de tous les cadres d'une même scène, placés par leur point 3D.
Ces couches partent de zéro : au début, le réseau rend exactement ce que rend celui dont il part.
"""

import math
from dataclasses import dataclass, replace

import torch
import torch.nn.functional as F
from torch import nn
from torch.utils.checkpoint import checkpoint

from affinite_contexte.descripteurs import N_CANAUX, centrer
from affinite_contexte.modele import I_NORMALE, I_POSITION, Couche, Rasters, Reseau, _bords, _entropie, _perte_regions, _reduire, log_cotes, reduire, transformer

from affinite_contexte.simulateur import N_REFLECTANCE
from labo.jetons import C as C_JET, FORME as FORME_JET, Ensemble, permuter, reduire_jetons
from labo.mesures2 import K as K_PLUS, NOMS as NOMS_PLUS, TEINTE_PLUS

COTE = 176


@dataclass
class Cadre:
    """`geo` : [7, H, W], point centré et réduit (3), normale (3), logarithme de la taille d'une cellule sur le rayon de l'objet."""
    r: Rasters
    geo: torch.Tensor
    e: torch.Tensor = None  # étiquettes [H, W], -1 : aucune
    p: torch.Tensor = None  # réflectance vraie [13, H, W], NaN : inconnue. À l'entraînement seulement
    plus: torch.Tensor = None  # mesures en plus [2 K, H, W] de `mesures2` : valeurs puis confiances. Rien : pas lues
    face: torch.Tensor = None  # relief lu dans la photo la plus de face [N_FACE, H, W] (`labo.face`, E101), ou rien
    jet: torch.Tensor = None  # jetons de lampes [C K, H, W] int8 (`labo.jetons`, E232), ou rien


def geo_de(r, P, N, centre, rayon):
    """Carte des points et des normales, aux cellules du raster. `P`, `N` : dans l'ordre du masque."""
    m = r.masque > 0
    g = r.x.new_zeros(7, *m.shape)
    g[:3, m] = ((P - centre) / rayon).T
    g[3:6, m] = N.T
    pas = float((P[1:] - P[:-1]).norm(dim=1).median())  # deux cellules voisines sur une ligne
    g[6, m] = math.log(max(pas / rayon, 1e-4)) + 4.5
    return g


def reduire_cadre(c, f, dy=0, dx=0):
    """Blocs de `f` x `f` cellules. L'étiquette d'un bloc est celle de la majorité de ses cellules."""
    if f == 1 and not dy and not dx:
        return c
    r = reduire(c.r, f, dy, dx)
    H, W = c.r.masque.shape
    h, w = (s * f for s in r.masque.shape)
    bord = lambda t, v=0.0: F.pad(t, (dx, w - W - dx, dy, h - H - dy), value=v)
    m = bord(c.r.masque)[None, None]
    s = F.avg_pool2d(m, f).clamp_min(1e-6)
    g = (F.avg_pool2d(bord(c.geo)[None] * m, f) / s)[0]
    g[3:6] = F.normalize(g[3:6], dim=0)
    g[6] = torch.where(r.masque > 0, g[6] + math.log(f), 0)
    e = None
    if c.e is not None:
        b = bord(c.e.float(), -1.0).long().view(h // f, f, w // f, f).permute(0, 2, 1, 3).reshape(h // f, w // f, f * f)
        k = int(b.max()) + 1
        votes = torch.zeros(*b.shape[:2], k + 1, device=b.device).scatter_add_(2, b + 1, torch.ones_like(b, dtype=torch.float32))
        votes[..., 0] *= 0.5  # une cellule sans étiquette compte moins
        e = votes.argmax(-1) - 1
        e = torch.where(r.masque > 0, e, -1)
    p = None
    if c.p is not None and e is not None:  # moyenne des cellules du bloc qui portent son étiquette
        sien = (bord(c.e.float(), -1.0).long() == e.repeat_interleave(f, 0).repeat_interleave(f, 1)) & ~bord(c.p[0], float("nan")).isnan()
        sien = sien.float()[None, None]
        n = F.avg_pool2d(sien, f)
        p = (F.avg_pool2d(bord(c.p).nan_to_num(0)[None] * sien, f) / n.clamp_min(1e-6))[0]
        p = torch.where(n[0] > 0, p, torch.nan)
    plus = None
    if c.plus is not None:  # chaque valeur pèse sa confiance : une cellule qui n'a rien vu ne tire pas le bloc vers zéro
        v, k = c.plus[:K_PLUS], c.plus[K_PLUS:]
        somme = F.avg_pool2d(bord(v * k)[None] * m, f)[0]
        poids = F.avg_pool2d(bord(k)[None] * m, f)[0]
        plus = torch.cat([somme / poids.clamp_min(1e-6) * (poids > 0), poids / s[0].clamp_min(1e-6)]) * (r.masque > 0)
    face = None if c.face is None else (F.avg_pool2d(bord(c.face)[None] * m, f) / s)[0]
    jet = None if c.jet is None else reduire_jetons(F.pad(c.jet, (dx, w - W - dx, dy, h - H - dy)), f, h // f, w // f)
    return Cadre(r, g, e, p, plus, face, jet)


def recentrer(x):
    """Refait les canaux qui dépendent de la scène (écarts à la médiane, couleur, position) sur les seules cellules données [N, C]."""
    x = torch.cat([centrer([x[:, :N_CANAUX].clone()])[0], x[:, N_CANAUX:]], 1)
    x[:, N_CANAUX:] = (x[:, N_CANAUX:] - x[:, N_CANAUX:].median(0).values).clamp(-4, 4)
    p = x[:, I_POSITION:I_POSITION + 3]
    p = p - p.mean(0)
    x[:, I_POSITION:I_POSITION + 3] = p / p.norm(dim=-1).quantile(0.9).clamp_min(1e-3)
    return x


def decouper(c, y0, x0, h=COTE, w=COTE):
    """Tuile de `h` x `w` cellules, aux canaux recentrés sur elle-même : c'est ainsi que t13 la lit le mieux (0,57 contre 0,11 sur `s11`). Sa
    place dans l'objet reste dans `geo`."""
    r, q = c.r, c.r.q
    s, sq = (slice(y0, y0 + h), slice(x0, x0 + w)), (slice(y0 * q, (y0 + h) * q), slice(x0 * q, (x0 + w) * q))
    x, m = r.x[:, s[0], s[1]].clone(), r.masque[s] > 0
    if int(m.sum()) > 50:
        x[:, m] = recentrer(x[:, m].T).T
    t = Rasters(x, r.relief[:, sq[0], sq[1]], r.masque[s], r.masque_px[sq], q)
    return Cadre(t, c.geo[:, s[0], s[1]], None if c.e is None else c.e[s], None if c.p is None else c.p[:, s[0], s[1]],
                 None if c.plus is None else c.plus[:, s[0], s[1]], None if c.face is None else c.face[:, s[0], s[1]], None if c.jet is None else c.jet[:, s[0], s[1]])


def aveugler(c):
    """Le même cadre sans rien qui dise la forme : ni cavité, ni normale, ni position. Il reste ce que la matière fait de la lumière."""
    x, geo = c.r.x.clone(), c.geo.clone()
    x[:2], x[I_NORMALE:I_POSITION + 3], geo[:6] = 0, 0, 0
    face = None if c.face is None else c.face.clone()
    if face is not None:
        face[-3:-1] = 0  # l'inclinaison dans la vue choisie et ce qu'on y gagne disent aussi la forme
    jet = None if c.jet is None else c.jet.clone()
    if jet is not None:
        jet.view(C_JET, -1, *jet.shape[1:])[list(FORME_JET)] = 0
    return Cadre(replace(c.r, x=x), geo, c.e, c.p, c.plus, face, jet)


def tourner_cadre(c, k, perm, teinte=False):
    """Une symétrie de l'image et une permutation des couleurs. La géométrie 3D ne bouge pas : seules ses cellules changent de place."""
    g, e, p, plus, face, jet = c.geo, c.e, c.p, c.plus, c.face, c.jet
    if jet is not None and teinte:
        jet = permuter(jet, perm)
    # les énergies de `face` ne dépendent pas du sens de l'image
    if p is not None and teinte:
        p = p[[*range(8), *(8 + i for i in perm), 11, 12]]
    if plus is not None and teinte:
        ordre = torch.arange(len(plus), device=plus.device)
        for debut in (0, K_PLUS):
            ordre[[debut + j for j in TEINTE_PLUS]] = ordre.new_tensor([debut + TEINTE_PLUS[i] for i in perm])
        plus = plus[ordre]
    for bit, geste in ((1, lambda x: x.flip(-1)), (2, lambda x: x.flip(-2)), (4, lambda x: x.transpose(-1, -2))):
        if k & bit:
            g, e, p, plus, face, jet = (None if x is None else geste(x) for x in (g, e, p, plus, face, jet))
    return Cadre(transformer(c.r, k, perm, teinte), g, e, p, plus, face, jet)


def remplir(c, H, W):
    """Complète un cadre par du vide jusqu'à `H` x `W` cellules."""
    h, w = c.r.masque.shape
    if (h, w) == (H, W):
        return c
    p, q = (0, W - w, 0, H - h), c.r.q
    r = Rasters(F.pad(c.r.x, p), F.pad(c.r.relief, tuple(x * q for x in p)), F.pad(c.r.masque, p), F.pad(c.r.masque_px, tuple(x * q for x in p)), q)
    return Cadre(r, F.pad(c.geo, p), None if c.e is None else F.pad(c.e, p, value=-1), None if c.p is None else F.pad(c.p, p, value=float("nan")),
                 None if c.plus is None else F.pad(c.plus, p), None if c.face is None else F.pad(c.face, p), None if c.jet is None else F.pad(c.jet, p))


def _rope3(q, pos):
    """Encodage rotatif sur trois axes : un tiers des canaux par axe, le reste sans position."""
    d = q.shape[-1] // 6
    f = 40.0 * 100.0 ** (-torch.arange(d, device=q.device, dtype=torch.float32) / d)
    a = torch.cat([pos[..., i:i + 1] * f for i in range(3)], -1)[:, None]
    c, s = a.cos().to(q.dtype), a.sin().to(q.dtype)
    u, v, reste = q[..., :3 * d], q[..., 3 * d:6 * d], q[..., 6 * d:]
    return torch.cat([u * c - v * s, u * s + v * c, reste], -1)


class Globale(Couche):
    """Attention entre tous les jetons d'une scène, quels que soient leur cadre et leur taille."""

    def __init__(self, d, tetes):
        super().__init__(d, tetes)
        self.e1, self.e2 = nn.Parameter(torch.zeros(d)), nn.Parameter(torch.zeros(d))

    def forward(self, x, pos, masque):
        B, N, D = x.shape
        q, k, v = self.qkv(self.n1(x)).view(B, N, 3, self.tetes, -1).permute(2, 0, 3, 1, 4)
        q, k = _rope3(self.nq(q), pos), _rope3(self.nk(k), pos)
        y = F.scaled_dot_product_attention(q, k, v, attn_mask=masque)
        x = x + self.e1 * self.sortie(y.transpose(1, 2).reshape(B, N, D))
        return x + self.e2 * self.mlp(self.n2(x))


def paquets(tailles, cout, k, fixe=0.0):
    """Range des cadres en `k` paquets au plus, de tailles voisines, pour payer le moins de remplissage : [(numéros, plus grande taille)].

    `tailles` : un tuple par cadre. `cout(taille)` : prix d'un cadre rempli à cette taille. `fixe` : prix d'un paquet de plus.
    """
    ordre = sorted(range(len(tailles)), key=lambda i: cout(tailles[i]))
    grand = lambda a, b: tuple(map(max, zip(*(tailles[i] for i in ordre[a:b]))))
    mieux = [(0.0, [])] + [(math.inf, [])] * len(ordre)
    for _ in range(k):
        for b in range(len(ordre), 0, -1):
            for a in range(b):
                c = mieux[a][0] + (b - a) * cout(grand(a, b)) + fixe
                if c < mieux[b][0]:
                    mieux[b] = c, mieux[a][1] + [(a, b)]
    return [(ordre[a:b], grand(a, b)) for a, b in mieux[-1][1]]


def _couche_par_paquets(couche, t, pos, garde, plan):
    """Une couche d'attention paquet par paquet. Les jetons utiles sont en tête de chaque ligne de `garde` : le résultat ne change pas,
    et les places au-delà de la taille d'un paquet ne sont lues par personne."""
    s = None
    for idx, (n,) in plan:
        i = torch.as_tensor(idx, device=t.device)
        g = garde[i, :n]
        y = couche(t[i, :n], pos[i, :n], None if bool(g.all()) else g[:, None, None, :])
        if s is None:
            s = y.new_zeros(t.shape)
        s[i, :n] = y
    return s


def _blocs_par_paquets(blocs, x, m, plan, f, sobre):
    """Les blocs de convolution à la taille de chaque paquet. Tout est nul hors de l'objet : le bord d'un paquet vaut le remplissage."""
    if len(plan) == 1 and plan[0][1] == tuple(s * f for s in x.shape[-2:]):
        for b in blocs:
            x = sobre(b, x, m)
        return x
    sortie = None
    for idx, (h, w) in plan:
        i = torch.as_tensor(idx, device=x.device)
        y, mg = x[i, :, :h // f, :w // f], m[i, :, :h // f, :w // f]
        for b in blocs:
            y = sobre(b, y, mg)
        if sortie is None:
            sortie = y.new_zeros(x.shape)
        sortie[i, :, :h // f, :w // f] = y
    return sortie


MARGE_RELIEF = 8  # pixels : un peu plus que ce que voient les quatre convolutions du relief


class ReseauCadres(Reseau):
    sobre = False
    paquets = 3  # paquets de cadres de tailles voisines. 1 : tout à la taille du plus grand, comme avant

    def __init__(self, c1=128, c2=192, d=384, couches=8, tetes=6, dim_z=32, c_relief=32, globales=8, teinte=False, physique=False, plus=None, face=0, jetons=0):
        super().__init__(c1, c2, d, couches, tetes, dim_z, c_relief)
        self.config.update(globales=globales, teinte=teinte, physique=physique)
        if plus:  # branchement à part pour les mesures de `mesures2` : parti de zéro, il ne change rien au réseau dont on part
            self.config["plus"] = list(plus)
            self.plus = [NOMS_PLUS.index(n) for n in plus]
            self.register_buffer("moyenne_plus", torch.zeros(len(plus)))
            self.register_buffer("ecart_plus", torch.ones(len(plus)))
            self.entree_plus = nn.Conv2d(2 * len(plus) + 1, c1, 1, bias=False)  # valeurs, confiances, présence
            nn.init.zeros_(self.entree_plus.weight)
        else:
            self.plus = None
        self.tete = nn.Conv2d(c1, 2 * N_REFLECTANCE, 1) if physique else None  # réflectance et son incertitude, demandées à l'entraînement seulement
        self.globales = nn.ModuleList([Globale(d, tetes) for _ in range(globales)])
        self.place3 = nn.Sequential(nn.Linear(7 + 36, d), nn.GELU(), nn.Linear(d, d))
        nn.init.zeros_(self.place3[2].weight), nn.init.zeros_(self.place3[2].bias)
        self.face = None  # créé en dernier : à graine égale, les autres couches sont celles d'un réseau sans lui
        if face:  # relief de face (E101) : la dernière couche part de zéro
            self.config["face"] = face
            self.face = nn.Sequential(nn.Conv2d(face + 1, 64, 1), nn.GELU(), nn.Conv2d(64, c1, 1))
            nn.init.zeros_(self.face[2].weight), nn.init.zeros_(self.face[2].bias)
        self.ensemble = None
        if jetons:  # un ensemble de lampes par cellule (E232), parti de zéro lui aussi
            self.config["jetons"] = jetons
            self.ensemble = Ensemble(c1, jetons)

    def _lampes(self, cadres, m):
        """[B, c1, H, W] : ce que l'ensemble des lampes dit de chaque cellule. À l'entraînement, chaque cadre perd une part de ses jetons, et parfois tous."""
        B, _, H, W = m.shape
        sorties = [m.new_zeros(self.config["c1"], H, W) for _ in range(B)]
        for b, c in enumerate(cadres):
            if c.jet is None:
                continue
            i = torch.nonzero(m[b, 0].flatten() > 0)[:, 0]
            t, part = c.jet.flatten(1)[:, i].T, 1.0
            if self.training:
                u = float(torch.rand(()))
                if u < 0.1:
                    continue
                part = torch.full((len(i),), 0.25 + 0.75 * u, device=m.device)
            f = (lambda *a: checkpoint(self.ensemble, *a, use_reentrant=False)) if torch.is_grad_enabled() else self.ensemble
            v = [f(t[a:a + 20_000], part[a:a + 20_000] if torch.is_tensor(part) else part) for a in range(0, len(t), 20_000)]
            carte = m.new_zeros(self.config["c1"], H * W).index_copy(1, i, torch.cat(v).T.to(m.dtype))
            sorties[b] = carte.view(-1, H, W)
        return torch.stack(sorties)

    def forward(self, cadres, scene=None):
        """`cadres` : liste de `Cadre`. `scene` : numéro de scène de chaque cadre, croissant. Sans lui, chaque cadre est une scène.

        Rend `z` par cellule de chaque cadre [B, D, H, W], puis par jeton, avec le masque et la place des jetons."""
        H, W = (max(c.r.masque.shape[i] for c in cadres) for i in (0, 1))
        propres = [tuple(-(-n // 4) * 4 for n in c.r.masque.shape) for c in cadres]  # avant remplissage
        plan = paquets(propres, lambda s: s[0] * s[1], self.paquets, 4000) if self.paquets > 1 else [(list(range(len(cadres))), (H, W))]
        cadres = [remplir(c, H, W) for c in cadres]
        lots = [c.r for c in cadres]
        dev = lots[0].x.device
        scene = torch.arange(len(cadres), device=dev) if scene is None else torch.as_tensor(scene, device=dev)
        m = torch.stack([r.masque for r in lots])[:, None]
        x = torch.stack([r.x for r in lots])
        x = ((x - self.moyenne[None, :, None, None]) / self.ecart[None, :, None, None]).clamp(-6, 6) * m
        # À l'entraînement, les blocs à pleine grille se recalculent au retour : un tiers de temps en plus, moitié moins de mémoire
        sobre = (lambda f, *a: checkpoint(f, *a, use_reentrant=False)) if self.sobre and torch.is_grad_enabled() else lambda f, *a: f(*a)
        textures = []
        for r, (h_, w_) in zip(lots, propres):
            q, (h_, w_) = r.q, (min(h_, H), min(w_, W))
            sh, sw = (slice(0, n * q + (MARGE_RELIEF if self.paquets > 1 else H * W * q)) for n in (h_, w_))  # au-delà, rien ne se voit d'ici
            mp = r.masque_px[None, None, sh, sw]
            t = (sobre(self.relief, torch.cat([r.relief[None, :, sh, sw], mp], 1)) * mp)[..., :h_ * q, :w_ * q]
            mp = mp[..., :h_ * q, :w_ * q]
            t = F.avg_pool2d(t, q) / F.avg_pool2d(mp, q).clamp_min(0.1) if q > 1 else t
            textures.append(F.pad(t, (0, W - w_, 0, H - h_)))
        x1 = self.entree(torch.cat([x, torch.cat(textures) * m, m], 1)) * m
        if self.plus:
            x1 = x1 + self.entree_plus(self._entree_plus(cadres, m)) * m
        if self.face is not None:
            if any(c.face is None for c in cadres):
                raise ValueError("ce réseau lit le relief de face : il manque à un cadre (labo.face, --faces)")
            x1 = x1 + self.face(torch.cat([torch.stack([c.face for c in cadres]), m], 1)) * m
        if self.ensemble is not None:
            x1 = x1 + self._lampes(cadres, m) * m
        x1 = _blocs_par_paquets(self.b1, x1, m, plan, 1, sobre)
        x2, m2 = _reduire(x1, m)
        x2 = self.v2(x2) * m2
        simple = lambda f, *a: f(*a)
        x2 = _blocs_par_paquets(self.b2, x2, m2, plan, 2, simple)
        x3, m3 = _reduire(x2, m2)
        x3 = self.v3(x3)
        B, D, h, w = x3.shape
        plein = m3[:, 0].flatten(1) > 0
        n = int(plein.sum(1).max())
        ordre = torch.argsort(~plein, dim=1, stable=True)[:, :n]
        garde = plein.gather(1, ordre)
        prendre = lambda y: y.flatten(2).transpose(1, 2).gather(1, ordre[..., None].expand(-1, -1, y.shape[1]))
        t = prendre(x3)
        pos = torch.stack([ordre // w, ordre % w], -1).float()
        centre = (pos * garde[..., None]).sum(1, keepdim=True) / garde.sum(1)[:, None, None]
        rel = pos - centre
        taille = ((rel**2).sum(-1) * garde).sum(1).div(garde.sum(1)).sqrt().clamp_min(1)[:, None, None]
        f = (rel / taille)[..., None] * (2.0 ** torch.arange(6, device=dev)) * math.pi / 4
        t = t + self.place(torch.cat([f.sin().flatten(2), f.cos().flatten(2)], -1))
        # Place de chaque jeton dans l'objet : moyenne des cellules qu'il couvre
        geo = torch.stack([c.geo for c in cadres])
        s = F.avg_pool2d(m, 4)
        g = prendre(F.avg_pool2d(geo * m, 4) / s.clamp_min(1e-3))
        f = g[..., :3, None] * (2.0 ** torch.arange(6, device=dev)) * math.pi / 2
        if len(self.globales):
            t = t + self.place3(torch.cat([g, f.sin().flatten(2), f.cos().flatten(2)], -1)) * garde[..., None]
        masque = garde[:, None, None, :] if not bool(garde.all()) else None
        # Rangement des jetons par scène : [S, M, D]
        S = int(scene.max()) + 1
        b_, j_ = torch.nonzero(garde, as_tuple=True)
        sc = scene[b_]
        compte = torch.bincount(sc, minlength=S)
        rang = torch.arange(len(sc), device=dev) - torch.cat([compte.new_zeros(1), compte.cumsum(0)[:-1]])[sc]
        M = int(compte.max())
        la = torch.zeros(S, M, dtype=torch.bool, device=dev)
        la[sc, rang] = True
        p3 = g.new_zeros(S, M, 3)
        p3[sc, rang] = g[b_, j_, :3]
        ms = la[:, None, None, :] if not bool(la.all()) else None
        # Paquets de cadres et de scènes selon leur nombre de jetons : l'attention coûte son carré
        cout = lambda s: s[0] * (s[0] + 600)
        par_cadre = paquets([(k,) for k in garde.sum(1).tolist()], cout, self.paquets, 3e5) if self.paquets > 1 else None
        par_scene = paquets([(k,) for k in compte.tolist()], cout, self.paquets, 3e5) if self.paquets > 1 else None
        for i, c in enumerate(self.couches):
            t = c(t, pos, masque) if par_cadre is None else _couche_par_paquets(c, t, pos, garde, par_cadre)
            if i >= len(self.couches) - len(self.globales):
                u = t.new_zeros(S, M, D)
                u[sc, rang] = t[b_, j_]
                gl = self.globales[i - len(self.couches) + len(self.globales)]
                u = gl(u, p3, ms) if par_scene is None else _couche_par_paquets(gl, u, p3, la, par_scene)
                t = t.clone()
                t[b_, j_] = u[sc, rang].to(t.dtype)
        t = self.norme(t)
        zj = self.z_jeton(t)
        x3 = x3.new_zeros(B, h * w, D).to(t.dtype).scatter(1, ordre[..., None].expand(-1, -1, D), t * garde[..., None])
        x3 = x3.transpose(1, 2).view(B, D, h, w)
        y = self.r2(F.interpolate(x3, scale_factor=2, mode="nearest")) * m2 + x2
        y = _blocs_par_paquets(self.d2, y, m2, plan, 2, simple)
        y = self.r1(F.interpolate(y, scale_factor=2, mode="nearest")) * m + x1
        y = _blocs_par_paquets(self.d1, y, m, plan, 1, sobre)
        self.lu = self.tete(y) if self.tete is not None and torch.is_grad_enabled() else None
        self.vrai = [c.p for c in cadres]
        return self.z(y), zj, garde, ordre, [c.e for c in cadres], scene

    def _entree_plus(self, cadres, m):
        """[B, 2 n + 1, H, W] : valeurs ramenées à la moyenne et pesées par leur confiance, confiances, présence. Tout nul sans mesures."""
        H, W = m.shape[-2:]
        n = len(self.plus)
        sortie = []
        for c, mc in zip(cadres, m):
            if c.plus is None:
                sortie.append(mc.new_zeros(2 * n + 1, H, W))
                continue
            v, k = c.plus[self.plus].float(), c.plus[[K_PLUS + i for i in self.plus]].float()
            v = ((v - self.moyenne_plus[:, None, None]) / self.ecart_plus[:, None, None]).clamp(-6, 6) * (k > 0) * k
            sortie.append(torch.cat([v, k, torch.ones_like(mc)]) * mc)
        return torch.stack(sortie)


def depuis(poids, dev="cpu", **autres):
    """Réseau à cadres qui part des poids d'un `Reseau` (ou d'un autre réseau à cadres)."""
    lu = torch.load(poids, map_location=dev, weights_only=False)
    lu = lu["membres"][0] if "membres" in lu else lu
    r = ReseauCadres(**{**lu["config"], **autres}).to(dev)
    manque = r.load_state_dict(lu["ema"], strict=False)
    assert not manque.unexpected_keys, manque.unexpected_keys[:3]
    return r


def perte_physique(reseau):
    """Vraisemblance de la réflectance vraie sous une loi normale par cellule. Une rugosité qu'aucun reflet ne montre peut rester incertaine."""
    connus = [b for b, p in enumerate(reseau.vrai) if p is not None and bool((~p[0].isnan()).any())]
    if not connus:
        return reseau.lu.sum() * 0, None
    s, ecarts = 0, []
    for b in connus:
        p = reseau.vrai[b]
        ici = ~p[0].isnan()
        v, lu = p[:, ici].float(), reseau.lu[b][:, ici].float()
        moy, log_s = lu[:N_REFLECTANCE], lu[N_REFLECTANCE:].clamp(-3, 2)
        poids = v.new_tensor([1.0] * 8 + [3.0] * 3 + [1.0] * 2)[:, None]  # une teinte varie bien moins qu'un reflet
        d = (moy - v) * poids
        s = s + (0.5 * (d * torch.exp(-log_s)) ** 2 + log_s).clamp(max=50).mean()
        ecarts.append(d.detach().abs().mean())
    return s / len(connus), torch.stack(ecarts).mean()


def _tirer(e, n, g):
    """Cellules d'un cadre : un tiers au hasard, un tiers équilibré entre matières, un tiers près des frontières."""
    v = e.flatten()
    i = torch.nonzero(v >= 0)[:, 0]
    if not len(i):
        return i
    poids = 1 / torch.bincount(v[i]).float()[v[i]]
    s = [i[torch.randint(len(i), (n,), generator=g, device=i.device)], i[torch.multinomial(poids, n, replacement=True, generator=g)]]
    bord = torch.nonzero(_bords(e).flatten())[:, 0]
    if len(bord):
        s.append(bord[torch.randint(len(bord), (n,), generator=g, device=i.device)])
    return torch.cat(s)


def perte_cadres(sortie, reseau, g, m_max=1500, regions=0.5, comptes=None, second=None):
    """Entropie sur les paires de cellules d'une même scène, cadres mélangés, puis sur les jetons. Les régions se comparent dans chaque cadre.

    `comptes` : par scène, rien ou une matrice [n, n] entre étiquettes, 0 pour une paire de matières que la perte ignore.
    `second` (E269) : ([par cadre, la description [d, H, W] d'un autre avis ou rien], son biais). La perte porte alors sur la somme des deux cotes, celle que la chaîne utilise : le réseau n'apprend plus à répéter cet avis, mais à le corriger."""
    z, zj, garde, ordre, cartes, scene = sortie
    S = int(scene.max()) + 1
    total = z.new_zeros((), dtype=torch.float32)
    h, l = cartes[0].shape[0] // 4, cartes[0].shape[1] // 4
    for s in range(S):
        ici = torch.nonzero(scene == s)[:, 0].tolist()
        compte = comptes[s] if comptes else None
        poids = lambda e: 1.0 if compte is None else compte[e][:, e]
        zs, es, js, ej, ss = [], [], [], [], []
        avec = second is not None and all(second[0][b] is not None for b in ici)
        for b in ici:
            e = cartes[b]
            i = _tirer(e, max(150, m_max // 3 // len(ici)), g)
            if not len(i):
                continue
            zc = z[b].flatten(1)
            zs.append(zc[:, i].T), es.append(e.flatten()[i])
            if avec:
                H, W = second[0][b].shape[1:]
                assert H <= e.shape[0] and W <= e.shape[1] and not (e[H:] >= 0).any() and not (e[:, W:] >= 0).any(), (second[0][b].shape, e.shape)
                sc = F.pad(second[0][b], (0, e.shape[1] - W, 0, e.shape[0] - H)).flatten(1)  # le réseau borde ses cadres à droite et en bas
                ss.append(sc[:, i].T)
            blocs = e.reshape(h, 4, l, 4).permute(0, 2, 1, 3).reshape(h * l, 16)
            vote = torch.where(blocs[:, 5] >= 0, blocs[:, 5], blocs.amax(1))[ordre[b][garde[b]]]
            ok = vote >= 0
            js.append(zj[b][garde[b]][ok]), ej.append(vote[ok])
            if regions:
                j = torch.nonzero(e.flatten() >= 0)[:, 0]
                pos = torch.stack([j // e.shape[1], j % e.shape[1]], 1).float()
                total = total + regions / len(ici) * _perte_regions(zc[:, j].T, e.flatten()[j], pos, reseau.biais, g, compte=compte, second=(sc[:, j].T, second[1]) if avec else None)
        if not zs:
            continue
        cotes = log_cotes(torch.cat(zs), torch.cat(zs), reseau.biais)
        if avec:
            cotes = cotes + log_cotes(torch.cat(ss), torch.cat(ss), second[1])
        total = total + _entropie(cotes, torch.cat(es), poids(torch.cat(es)))
        zt, et = torch.cat(js), torch.cat(ej)
        if len(zt) > 2500:
            k = torch.randperm(len(zt), generator=g, device=zt.device)[:2500]
            zt, et = zt[k], et[k]
        total = total + 0.3 * _entropie(log_cotes(zt, zt, reseau.biais_jeton), et, poids(et))
    return total / S
