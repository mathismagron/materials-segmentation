"""Descripteurs physiques d'une scène, calculés de la même façon sur les vraies images et sur le simulateur.

Entrée : un `Lot` (mesures par pixel de la vue de référence, mesures par cellule dans les autres vues). Sortie :

- par pixel, les pentes du micro-relief : normale photométrique contre normale lissée du maillage.
- par cellule, la réflectance totale puis le seul reflet en fonction de l'angle au miroir, le second en unités d'un
  diélectrique ordinaire (F0 = 0,04), avec la couverture de chaque tranche, la couleur du reflet, la base diffuse et sa stabilité entre vues.

Aucune constante ne dépend du nombre ni de la place des LED : seuls comptent les angles et la couverture.
"""

import math
from dataclasses import dataclass, fields, replace

import numpy as np
import torch
import torch.nn.functional as F

from .calibration import echelle_rvb

TRANCHES = (0.0, 2.5, 5.0, 7.5, 10.0, 13.0, 17.0, 22.0, 28.0, 35.0, 43.0, 53.0, 66.0)
F0 = 0.04
RAYON_LISSAGE_MM = 1.2
PAS_REBOND = 4  # cellules entre deux points de rebond
GRIS = 0.3      # albédo de la peinture uniforme de `repeindre`
N_TEXTURE = 6
N_CANAUX = 2 + N_TEXTURE + 7 * len(TRANCHES) + 20
N_RELIEF = 6


@dataclass
class Lot:
    """Une scène. `Np` pixels de la vue de référence, `Nc` cellules, `V` vues, `L` LED."""
    H: int
    W: int
    q: int
    pas: float                 # mm par pixel de la vue de référence
    px: torch.Tensor           # [Np] indice du pixel dans la grille (H q, W q)
    cellule: torch.Tensor      # [Np] indice de sa cellule, de 0 à Nc - 1
    grille: torch.Tensor       # [Nc] indice de la cellule dans la grille (H, W)
    rep: torch.Tensor          # [Nc] pixel représentant
    P: torch.Tensor            # [Np, 3] mm
    Ng: torch.Tensor           # [Np, 3] normale du maillage
    Y: torch.Tensor            # [Np, L, 3] image sans le noir, divisée par l'échelle RVB du capteur
    ok: torch.Tensor           # [Np, L] éclairé, non saturé
    Ya: torch.Tensor           # [Nc, V - 1, L, 3]
    oka: torch.Tensor          # [Nc, V - 1, L]
    C: torch.Tensor            # [V, 3] centres des caméras
    Lp: torch.Tensor           # [V, L, 3] LED
    La: torch.Tensor           # [V, L, 3] axes des LED
    mu: torch.Tensor           # [L]
    I0: torch.Tensor           # [L]
    axes: torch.Tensor         # [3, 3] axes x, y, z de la caméra de référence, en colonnes
    cases: torch.Tensor        # [Ng] place des points de rebond dans la grille grossière
    recu: torch.Tensor         # [Ng, V, L] irradiance sur pi des rebonds invisibles de la référence, pour un albédo de 1
    ferme: torch.Tensor        # [Ng] part de l'hémisphère bouchée par l'objet
    touchees: torch.Tensor     # [Ng, S] cellule touchée par chaque rayon, -1 si aucune ou invisible
    vrai: torch.Tensor = None  # [Nc, 13] réflectance vraie de chaque cellule, connue du simulateur seul (`simulateur.reflectance`)

    def vers(self, appareil):
        return Lot(**{c.name: (v.to(appareil) if torch.is_tensor(v := getattr(self, c.name)) else v)
                      for c in fields(self)})


def depuis_cache(chemin, n_vues=None, appareil="cpu"):
    """Lit un cache de `extraction.py`, ou le dictionnaire que rend `extraire`. `n_vues` garde seulement les premières vues (1 : la référence seule)."""
    if isinstance(chemin, dict):
        c = chemin
    else:
        with np.load(chemin) as z:
            c = {k: z[k] for k in z.files}
    h, w, q = (int(x) for x in c["forme"])
    n_led = int(c["n_led"])
    v = c["autres"].shape[1] + 1 if n_vues is None else min(n_vues, c["autres"].shape[1] + 1)
    t = lambda x, d=torch.float32: torch.as_tensor(np.ascontiguousarray(x), dtype=d, device=appareil)
    echelle = t(echelle_rvb()) * 64.0
    py, px = c["px"][:, 0].astype(np.int64), c["px"][:, 1].astype(np.int64)
    cellule = np.searchsorted(c["cellules"], (py // q) * w + px // q)
    ok = np.unpackbits(c["ok"], axis=1, count=n_led).astype(bool)
    oka = np.unpackbits(c["ok_autres"], axis=1, count=(c["autres"].shape[1]) * n_led).astype(bool)
    oka = oka.reshape(len(c["cellules"]), -1, n_led)[:, : v - 1]
    lot = Lot(H=h, W=w, q=q, pas=float(c["pas_mm"]), px=t(py * w * q + px, torch.long), cellule=t(cellule, torch.long),
               grille=t(c["cellules"], torch.long), rep=t(c["rep"], torch.long), P=t(c["points"]), Ng=t(c["normales"]),
               Y=t(c["mesures"]) / echelle, ok=t(ok & c["touche"][:, None], torch.bool),
               Ya=t(c["autres"][:, : v - 1]) / echelle, oka=t(oka, torch.bool), C=t(c["cameras"][:v]),
               Lp=t(c["led_pos"][:v]), La=t(c["led_axe"][:v]), mu=t(c["led_mu"]), I0=t(c["led_I0"]), axes=t(c["Rref"]),
               cases=t(c["indirect_cases"], torch.long), recu=t(c["indirect"][:, :v]), ferme=t(c["indirect_ferme"]),
               touchees=t(c["indirect_touchees"], torch.long))
    if "gardees" in c:
        lot.gardees = t(c["gardees"][:v], torch.bool)
    return lot


def regrouper(lot, f):
    """Le même objet avec des cellules `f` fois plus grandes : les mesures s'ajoutent avant tout descripteur (E034).

    Moyenner des descripteurs déjà calculés moyenne des rapports et des logarithmes, ce que l'entraînement ne montre jamais.
    Rend le lot et, pour chaque ancienne cellule, le numéro de la nouvelle.
    """
    n_c = len(lot.grille)
    if f == 1:
        return lot, torch.arange(n_c, device=lot.grille.device)
    H, W, q = -(-lot.H // f), -(-lot.W // f), lot.q * f
    ligne, colonne = lot.px // (lot.W * lot.q), lot.px % (lot.W * lot.q)
    grille, cellule = ((ligne // q) * W + colonne // q).unique(return_inverse=True)
    vers = torch.searchsorted(grille, (lot.grille // lot.W // f) * W + lot.grille % lot.W // f)
    n = len(grille)
    # Pixel représentant : le plus proche du centre parmi ceux qui touchent le maillage
    c = (q - 1) / 2
    ecart = (ligne % q - c) ** 2 + (colonne % q - c) ** 2 + 1e6 * (lot.Ng.abs().sum(-1) == 0)
    ordre = torch.argsort(ecart, stable=True)
    ordre = ordre[torch.argsort(cellule[ordre], stable=True)]
    premier = torch.cat([ordre.new_zeros(1), torch.bincount(cellule, minlength=n).cumsum(0)[:-1]])
    rep = ordre[premier]
    # Autres vues : moyenne des mesures éclairées, LED par LED. Les drapeaux sont ceux du représentant, comme à l'extraction
    poids = lot.oka.float()
    somme = lot.Ya.new_zeros(n, *lot.Ya.shape[1:]).index_add_(0, vers, lot.Ya * poids[..., None])
    nombre = poids.new_zeros(n, *poids.shape[1:]).index_add_(0, vers, poids)
    # Rebonds : les points de calcul de chaque grand bloc se réunissent, et `S` de leurs rayons sont gardés
    pas = lambda x: -(-x // PAS_REBOND)
    y, x = lot.cases // pas(lot.W), lot.cases % pas(lot.W)
    cases, bloc = ((y // f) * pas(W) + x // f).unique(return_inverse=True)
    m = torch.bincount(bloc, minlength=len(cases)).float()
    moyenne = lambda v: v.new_zeros(len(cases), *v.shape[1:]).index_add_(0, bloc, v) / m.view(-1, *[1] * (v.dim() - 1))
    S = lot.touchees.shape[1]
    g = torch.Generator(lot.P.device).manual_seed(0)
    hasard = torch.argsort(torch.rand(lot.touchees.numel(), generator=g, device=lot.P.device))
    du_bloc = bloc[:, None].expand(-1, S).reshape(-1)[hasard]
    hasard = hasard[torch.argsort(du_bloc, stable=True)]
    debut = torch.cat([m.new_zeros(1), (m * S).cumsum(0)[:-1]]).long()
    rayons = lot.touchees.reshape(-1)[hasard[debut[:, None] + torch.arange(S, device=lot.P.device)]]
    return replace(lot, H=H, W=W, q=q, px=ligne * W * q + colonne, cellule=cellule, grille=grille, rep=rep,
                   Ya=somme / nombre.clamp_min(1)[..., None], oka=lot.oka[lot.cellule[rep]] & (nombre > 0), cases=cases,
                   recu=moyenne(lot.recu), ferme=moyenne(lot.ferme),
                   touchees=torch.where(rayons >= 0, vers[rayons.clamp_min(0)], -1)), vers


def eclairement(P, Lp, La, mu, I0):
    """Direction vers chaque LED [N, L, 3] et éclairement sans le cosinus [N, L]. `Lp` : [L, 3] ou [N, L, 3]."""
    l = Lp - P[:, None]
    d2 = (l * l).sum(-1).clamp_min(1e-6)
    l = l / d2.sqrt()[..., None]
    e = I0 * (-(l * La).sum(-1)).clamp_min(0) ** mu / d2
    return l, e.clamp_min(1e-9)


def luminance(x):
    """Moyenne des canaux bruts du capteur : une permutation des canaux ne la change pas."""
    return (x * _constante(x, "luminance")).sum(-1)


_CONSTANTES = {}


def _constante(x, nom):
    """Une constante sur le GPU de `x`, copiée une seule fois : chaque copie attendait la carte, et le blanc se relisait dans son fichier."""
    cle = nom, x.device, x.dtype
    if cle not in _CONSTANTES:
        v = x.new_tensor(echelle_rvb() if nom == "luminance" else TRANCHES)
        _CONSTANTES[cle] = v / v.sum() if nom == "luminance" else v
    return _CONSTANTES[cle]


def _exces_colore(ex3, ex, m, base, ok):
    """Somme RVB des reflets nets devant le diffus. Un excès faible garde la teinte du diffus, donc il compte peu."""
    p = ok * (m > 1.0) * (ex / (ex + base).clamp_min(1e-6)).clamp(0, 1) ** 3
    return torch.cat([(p[..., None] * ex3).sum(1), p.sum(1, keepdim=True)], 1)


def normer(v):
    return v / v.norm(dim=-1, keepdim=True).clamp_min(1e-8)


def _flou(carte, sigma):
    """Flou gaussien séparable de [C, H, W]."""
    r = max(1, int(math.ceil(2.5 * sigma)))
    x = torch.arange(-r, r + 1, device=carte.device, dtype=carte.dtype)
    g = torch.exp(-0.5 * (x / sigma) ** 2)
    g = g / g.sum()
    c = carte[:, None]
    c = F.conv2d(c, g.view(1, 1, 1, -1), padding=(0, r))
    return F.conv2d(c, g.view(1, 1, -1, 1), padding=(r, 0))[:, 0]


def etaler(recu, ferme, cases, grille, H, W, pas):
    """Lisse des valeurs connues sur une grille grossière et les interpole à chaque cellule."""
    h, w = -(-H // pas), -(-W // pas)
    x = torch.cat([recu.flatten(1), ferme[:, None], torch.ones_like(ferme)[:, None]], 1)
    carte = x.new_zeros(x.shape[1], (h + 1) * (w + 1))
    carte[:, (cases // w) * (w + 1) + cases % w] = x.T
    carte = _flou(carte.view(-1, h + 1, w + 1), 1.0).flatten(1)
    y, z = (grille // W + 0.5) / pas - 0.5, (grille % W + 0.5) / pas - 0.5
    y0, z0 = y.floor().clamp(0, h - 1).long(), z.floor().clamp(0, w - 1).long()
    fy, fz = (y - y0).clamp(0, 1), (z - z0).clamp(0, 1)
    k = y0 * (w + 1) + z0
    v = ((carte[:, k] * (1 - fz) + carte[:, k + 1] * fz) * (1 - fy)
         + (carte[:, k + w + 1] * (1 - fz) + carte[:, k + w + 2] * fz) * fy)
    v = v / v[-1:].clamp_min(1e-4)
    return v[:-2].T.reshape(len(grille), *recu.shape[1:]), v[-2]


def lisser(valeurs, lot, sigma):
    """Moyenne gaussienne de [Np, C] sur les seuls pixels de l'objet."""
    n = lot.H * lot.q * lot.W * lot.q
    carte = valeurs.new_zeros(valeurs.shape[1] + 1, n)
    carte[:-1, lot.px] = valeurs.T
    carte[-1, lot.px] = 1
    carte = _flou(carte.view(-1, lot.H * lot.q, lot.W * lot.q), sigma).flatten(1)[:, lot.px]
    return (carte[:-1] / carte[-1:].clamp_min(1e-6)).T


def resoudre3(A, b):
    """Systèmes 3 x 3 symétriques par la formule des cofacteurs (jamais cuSOLVER sur de petits lots)."""
    a, d, e = A[..., 0, 0], A[..., 0, 1], A[..., 0, 2]
    c, f, g = A[..., 1, 1], A[..., 1, 2], A[..., 2, 2]
    x, y, z = c * g - f * f, e * f - d * g, d * f - c * e
    det = (a * x + d * y + e * z).clamp_min(1e-12)
    u, v, w = a * g - e * e, d * e - a * f, a * c - d * d
    inv = torch.stack([torch.stack([x, y, z], -1), torch.stack([y, u, v], -1), torch.stack([z, v, w], -1)], -2)
    return (inv @ b[..., None])[..., 0] / det[..., None]


def _poids_robuste(r, w0, plancher):
    """Poids asymétrique : un excès (reflet) est rejeté plus vite qu'un manque (ombre douce, bruit)."""
    s = (w0 * r.abs().clamp(max=1.0)).sum(-1, keepdim=True) / w0.sum(-1, keepdim=True).clamp_min(1e-6)
    s = torch.maximum(s, plancher)
    return w0 / (1 + (r / torch.where(r > 0, 0.7 * s, 1.5 * s)) ** 2)


def stereophotometrie(y, l, ok, n, passes=6):
    """Ajuste `y = b . l` par pixel (`y` : luminance sur éclairement). Rend `b`, les poids et le résidu relatif."""
    w0 = ok.float()
    niveau = (y * w0).sum(-1) / w0.sum(-1).clamp_min(1)
    plancher = (0.01 * niveau + 2e-4)[:, None]
    w = w0
    b = n * niveau[:, None]
    for _ in range(passes):
        lw = l * w[..., None]
        A = lw.transpose(1, 2) @ l
        poids = 0.02 * w0.sum(-1).clamp_min(1)
        A = A + torch.diag_embed(poids[:, None].expand(-1, 3))
        amplitude = b.norm(dim=-1, keepdim=True)
        b = resoudre3(A, (lw * y[..., None]).sum(1) + poids[:, None] * amplitude * n)
        w = _poids_robuste(y - (l @ b[..., None])[..., 0], w0, plancher)
    r = y - (l @ b[..., None])[..., 0]
    residu = ((w * r * r).sum(-1) / w.sum(-1).clamp_min(1e-6)).sqrt() / niveau.clamp_min(1e-5)
    return b, w, residu


def _remplacer_diffus(Y, cible):
    """Remplace la couleur diffuse de mesures [N, L, 3] par `cible` [N, 1], en gardant l'excès spéculaire.

    La couleur d'un point est sa médiane sur les LED. Elle suit la lumière reçue jusqu'à 1,25 fois ce niveau, au-delà
    l'excès est gardé tel quel. Appliquer deux remplacements de suite revient donc à n'appliquer que le dernier.
    """
    t, k = Y.sort(1).values, Y.shape[1]
    med = (t[:, (k - 1) // 2] + t[:, k // 2]) / 2
    poids = (luminance(Y).clamp_min(0) / luminance(med).clamp_min(1e-6)[:, None]).clamp(max=1.25)
    return Y + (cible - med)[:, None] * poids[..., None]


def repeindre(lot, albedo=GRIS):
    """Repeint l'objet d'un gris uniforme, à partir de la seule géométrie.

    Une recoloration des images d'entrée n'a alors plus d'effet : elle est effacée ici, quelle qu'elle soit. Les LED qui
    éclairent un point à plus de 1,2 fois son niveau médian sont écartées : l'excès gardé tel quel y mêle du diffus.
    """
    def cible(P, N, Lp, La, ok):
        l, e = eclairement(P, Lp, La, lot.mu, lot.I0)
        recu = (l * N[:, None]).sum(-1).clamp_min(0) * e * ok
        t, k = recu.sort(1).values, recu.shape[1]
        niveau = (t[:, (k - 1) // 2] + t[:, k // 2])[:, None] / 2
        # Point à l'ombre de la moitié des LED : sa médiane est presque nulle, une recoloration n'y change rien
        ombre = niveau < 0.15 * t[:, -1:]
        return niveau * albedo / math.pi, ok & ((recu < 1.2 * niveau) | ombre)

    Y, ok, Ya, oka = torch.empty_like(lot.Y), lot.ok.clone(), lot.Ya.clone(), lot.oka.clone()
    for t in torch.arange(len(Y), device=Y.device).split(60_000):
        c, ok[t] = cible(lot.P[t], lot.Ng[t], lot.Lp[0], lot.La[0], lot.ok[t])
        Y[t] = _remplacer_diffus(lot.Y[t], c)
    ci, vi = torch.nonzero(lot.oka.any(-1), as_tuple=True)
    for i, v in zip(ci.split(60_000), vi.split(60_000)):
        r = lot.rep[i]
        c, oka[i, v] = cible(lot.P[r], lot.Ng[r], lot.Lp[v + 1], lot.La[v + 1], lot.oka[i, v])
        Ya[i, v] = _remplacer_diffus(lot.Ya[i, v], c)
    return replace(lot, Y=Y, Ya=Ya, ok=ok, oka=oka)


def rebonds(lot, albedo):
    """Lumière reçue par rebond à chaque cellule : irradiance sur pi [Nc, V, L, 3], et part d'hémisphère bouchée [Nc].

    Une surface mate renvoie vers toutes les directions ce que la caméra y voit sous la même LED. On lit donc les
    rebonds dans les images, tous ordres et toutes couleurs compris. Les surfaces cachées prennent l'albédo moyen.
    """
    n_g, S = lot.touchees.shape
    V, L = lot.recu.shape[1:]
    gain = albedo / (1 - 0.8 * albedo * lot.ferme[:, None])
    total = lot.recu[..., None] * gain[:, None, None]
    vue = lot.touchees >= 0
    if bool(vue.any()):
        l, e = eclairement(lot.P[lot.rep], lot.Lp[0], lot.La[0], lot.mu, lot.I0)
        nl = (l * lot.Ng[lot.rep][:, None]).sum(-1)
        q = torch.where((lot.ok[lot.rep] & (nl > 0.1))[..., None], lot.Y[lot.rep] / (e * nl.clamp_min(0.1))[..., None], torch.nan)
        couleur = lot.P.new_zeros(len(lot.P), 3)                                     # albédo sur pi des représentants
        couleur[lot.rep] = q.nanmedian(1).values.nan_to_num(0.0)
        g, s = torch.nonzero(vue, as_tuple=True)
        c = lot.touchees[g, s]
        images = torch.cat([lot.Y[lot.rep[c]][:, None], lot.Ya[c]], 1)             # [R, V, L, 3]
        sue = torch.cat([torch.ones_like(c[:, None], dtype=torch.bool), lot.oka[c].any(-1)], 1).float()
        somme = total.new_zeros(n_g, V, L, 3).index_add_(0, g, images * sue[..., None, None])
        nombre = total.new_zeros(n_g, V).index_add_(0, g, sue)
        # Rayons dont la cible n'est pas vue dans cette pose : supposés semblables aux autres
        moyenne = somme / nombre.clamp_min(1)[..., None, None]
        # Aucune cible vue dans cette pose : leur couleur, éclairée sans ombre portée, à 70 % (ombres inconnues)
        a, b = torch.nonzero((nombre == 0) & vue.any(1)[:, None], as_tuple=True)
        if len(a):
            cible = lot.touchees[a].clamp_min(0)                                    # [M, S]
            m, t = torch.nonzero(vue[a], as_tuple=True)
            r, v = lot.rep[cible[m, t]], b[m]
            l, e = eclairement(lot.P[r], lot.Lp[v], lot.La[v], lot.mu, lot.I0)
            recu = (l * lot.Ng[r][:, None]).sum(-1).clamp_min(0) * e
            estime = total.new_zeros(len(a), L, 3).index_add_(0, m, 0.7 * recu[..., None] * couleur[r][:, None])
            moyenne[a, b] = estime / vue[a].sum(1).clamp_min(1)[:, None, None]
        total = total + moyenne * (vue.sum(1).float() / S)[:, None, None, None]
    return etaler(total, lot.ferme, lot.cases, lot.grille, lot.H, lot.W, PAS_REBOND)


def _sans_rebond(y3, retour, nl, ok):
    """Retire la lumière renvoyée par l'objet. `retour` : irradiance sur pi rapportée à l'éclairement [N, L, 3].

    Le point reçoit `nl + pi * retour` et le renvoie selon son propre albédo, estimé par la médiane sur les LED.
    """
    recu = nl[..., None] + math.pi * retour
    rho = torch.where(ok[..., None], y3 / recu.clamp_min(0.02), torch.nan).nanmedian(1).values.nan_to_num(0.0)
    return y3 - rho[:, None] * math.pi * retour


def _par_cellule(valeurs, lot, n):
    return valeurs.new_zeros(n, *valeurs.shape[1:]).index_add_(0, lot.cellule, valeurs)


def _tranches(angle, poids, *valeurs):
    """Répartit [N, M] mesures sur les tranches d'angle, par interpolation linéaire : poids [N, B] puis sommes [N, B]."""
    bornes = _constante(angle, "tranches")
    i = torch.searchsorted(bornes, angle.contiguous(), right=True).clamp(1, len(TRANCHES) - 1)
    a = ((angle - bornes[i - 1]) / (bornes[i] - bornes[i - 1])).clamp(0, 1)
    sorties = [angle.new_zeros(len(angle), len(TRANCHES)) for _ in range(1 + len(valeurs))]
    for j, p in ((i - 1, 1 - a), (i, a)):
        for sortie, x in zip(sorties, (1.0, *valeurs)):
            sortie.scatter_add_(1, j, p * poids * x)
    return sorties


def _comprimer(m):
    """Échelle logarithmique signée : 0 pour rien, environ 1 pour un lobe large, 7 pour un vernis."""
    return torch.sign(m) * torch.log1p(m.abs())


def texture(relief, lot):
    """Statistiques locales des pentes, insensibles à la rotation : énergie par échelle, orientation. [Nc, N_TEXTURE]."""
    h, w = lot.H * lot.q, lot.W * lot.q
    carte = relief.new_zeros(5, h * w)
    carte[:4, lot.px] = relief[:, :4].T
    carte[4, lot.px] = 1
    carte = carte.view(5, h, w)
    m = carte[4:]
    flou = lambda x, s: _flou(torch.cat([x * m, m]), s)
    moyen = lambda x, s: (y := flou(x, s))[:-1] / y[-1:].clamp_min(0.05)
    niveaux = [carte[:4]] + [moyen(carte[:4], s) for s in (1.2, 3.0, 8.0)]
    sorties = []
    for i, fenetre in enumerate((4.0, 6.0, 12.0)):
        p, q, pm, qm = niveaux[i] - niveaux[i + 1]
        J = moyen(torch.stack([p * p, q * q, p * q, pm * pm + qm * qm]), fenetre)
        energie = J[0] + J[1]
        sorties.append(0.5 * torch.log(energie + 3e-5))
        if i < 2:
            sorties.append(((J[0] - J[1]) ** 2 + 4 * J[2] ** 2).sqrt() / (energie + 1e-5))
        if i == 1:
            sorties.append(0.5 * torch.log(J[3] + 3e-5))
    x = torch.stack(sorties).flatten(1)[:, lot.px].T
    n = len(lot.grille)
    return _par_cellule(x, lot, n) / _par_cellule(torch.ones_like(x[:, :1]), lot, n)


def centrer(liste):
    """Remplit les canaux fins : écart de chaque profil à la médiane de la scène, dilaté.

    Une petite différence nette compte alors autant qu'un reflet de métal. `liste` : les canaux [Nc, N_CANAUX] des
    objets d'une même scène, centrés ensemble.
    """
    x = torch.cat(liste)
    b, debut = len(TRANCHES), 2 + 2 * len(TRANCHES) + N_TEXTURE
    allure, profil, vu = x[:, debut:debut + b], x[:, debut + b:debut + 2 * b], x[:, debut + 2 * b:debut + 3 * b] > math.log1p(0.3)
    for k, (v, echelle) in enumerate(((profil, 0.15), (allure, 0.05))):
        mediane = torch.where(vu, v, torch.nan).nanmedian(0).values.nan_to_num(0.0)
        x[:, 2 + k * b:2 + (k + 1) * b] = ((v - mediane) / echelle).clamp(-5, 5) * vu
    return list(x.split([len(c) for c in liste]))


@torch.no_grad()
def descripteurs(lot, gris=None, bloc=40_000, garder=None):
    """Rend (canaux [Nc, N_CANAUX], relief [Np, N_RELIEF], logs de base diffuse [Nc, 3]).

    `gris` : albédo d'une peinture uniforme posée avant tout calcul, ou rien pour garder les images telles quelles.
    """
    n_px, n_c, n_b = len(lot.px), len(lot.grille), len(TRANCHES)
    sigma = max(RAYON_LISSAGE_MM / lot.pas, 1.0)
    lisse = normer(lisser(lot.Ng, lot, sigma))
    ng = normer(lisser(lot.Ng, lot, 0.6))
    vue = normer(lot.C[0] - lot.P)

    # Albédo moyen de l'objet, pour l'intensité des rebonds : première estimation, sans correction
    i = torch.arange(0, n_px, max(1, n_px // 6000), device=lot.P.device)
    l, e = eclairement(lot.P[i], lot.Lp[0], lot.La[0], lot.mu, lot.I0)
    nl = (l * ng[i][:, None]).sum(-1)
    q = torch.where((lot.ok[i] & (nl > 0.2))[..., None], lot.Y[i] / (e * nl.clamp_min(0.2))[..., None], torch.nan)
    albedo = (math.pi * q.nanmedian(1).values.nanmedian(0).values).nan_to_num(0.3).clamp(0.02, 0.9)
    retour, ferme = rebonds(lot, albedo)  # lus dans les images d'origine : ce sont elles qui contiennent les rebonds
    if garder is not None:  # pour qui refait les mêmes calculs sur le même lot (`labo.mesures2`)
        assert not gris
        garder.update(retour=retour, bloc=bloc, pixels={})
    if gris:
        lot = repeindre(lot, gris)

    base = lot.P.new_zeros(n_px, 3)
    nu = torch.zeros_like(base)
    residu = lot.P.new_zeros(n_px)
    confiance = lot.P.new_zeros(n_px)
    rgb = torch.zeros_like(base)
    somme, total, brut, cosinus = (lot.P.new_zeros(n_px, n_b) for _ in range(4))
    exces = lot.P.new_zeros(n_px, 4)
    for d in range(0, n_px, bloc):
        t = slice(d, min(d + bloc, n_px))
        l, e = eclairement(lot.P[t], lot.Lp[0], lot.La[0], lot.mu, lot.I0)
        ok = lot.ok[t] & ((l * ng[t][:, None]).sum(-1) > 0.05)
        y3 = lot.Y[t] / e[..., None]
        y3 = _sans_rebond(y3, retour[lot.cellule[t], 0] / e[..., None], (l * ng[t][:, None]).sum(-1).clamp_min(0), ok)
        y = luminance(y3)
        b, w, r = stereophotometrie(y, l, ok, ng[t])
        if garder is not None:
            garder["pixels"][d] = b, w, r
        amp = b.norm(dim=-1)
        n_ps = b / amp.clamp_min(1e-8)[:, None]
        cos = (n_ps * ng[t]).sum(-1)
        c = torch.sigmoid((0.12 - r) / 0.03) * torch.sigmoid((cos - 0.82) / 0.03) * (ok.sum(-1) >= 6)
        n = normer(c[:, None] * n_ps + (1 - c[:, None]) * ng[t])
        nl = (l * n[:, None]).sum(-1).clamp_min(0)
        # Amplitude diffuse relue avec la normale retenue, puis excès par rapport à cette base
        w = w * (nl > 0.05)
        den = (w * nl * nl).sum(-1).clamp_min(1e-6)
        rho3 = ((w * nl)[..., None] * y3).sum(1) / den[:, None]
        ex3 = y3 - rho3[:, None] * nl[..., None]
        ex = luminance(ex3)
        nv = (n * vue[t]).sum(-1).clamp_min(0.05)
        h = normer(l + vue[t][:, None])
        angle = torch.rad2deg(torch.acos((h * n[:, None]).sum(-1).clamp(-1, 1)))
        m = ex * 4 * nv[:, None] / F0
        total[t], somme[t], brut[t], cosinus[t] = _tranches(angle, ok.float(), m, y, nl)
        base[t], nu[t], residu[t], confiance[t], rgb[t] = b, n, r, c, rho3
        exces[t] = _exces_colore(ex3, ex, m, luminance(rho3)[:, None] * nl, ok)

    # Micro-relief : pentes dans le plan tangent, axes de l'image
    t1 = normer(lot.axes[:, 0] - (lisse @ lot.axes[:, 0])[:, None] * lisse)
    t2 = torch.linalg.cross(lisse, t1)
    pentes = lambda n: torch.stack([(n * t1).sum(-1), (n * t2).sum(-1)], -1) / (n * lisse).sum(-1, keepdim=True).clamp_min(0.2)
    n_ps = normer(base)
    relief = torch.cat([pentes(n_ps).clamp(-2, 2), pentes(lot.Ng).clamp(-2, 2),
                        _comprimer(10 * residu)[:, None], confiance[:, None]], 1)

    # Passage aux cellules, puis ajout des autres vues
    poids_px = _par_cellule(torch.ones_like(residu), lot, n_c)
    moyenne = lambda x: _par_cellule(x, lot, n_c) / (poids_px[:, None] if x.dim() > 1 else poids_px)
    nc = normer(moyenne(nu))
    if garder is not None:
        garder["nc"] = nc
    rgb_c, residu_c, conf_c, lisse_c = moyenne(rgb), moyenne(residu), moyenne(confiance), normer(moyenne(lisse))
    s_ref, t_ref = moyenne(somme), moyenne(total)
    exces_c = moyenne(exces)
    pc = lot.P[lot.rep]
    s_tot, t_tot, ex_tot = s_ref.clone(), t_ref.clone(), exces_c.clone()
    y_tot, nl_tot = moyenne(brut), moyenne(cosinus)
    n_v = len(lot.C)
    niveaux = rgb_c.new_full((n_c, n_v), 1e-4)
    pv, cv = torch.zeros_like(niveaux), torch.zeros_like(niveaux)
    niveaux[:, 0], pv[:, 0] = luminance(rgb_c), (t_ref.sum(-1) > 4).float()
    cv[:, 0] = (nc * normer(lot.C[0] - pc)).sum(-1)
    if n_v > 1:
        # Toutes les autres vues d'un coup : une ligne par couple (cellule, vue) utile
        ci, vi = torch.nonzero(lot.oka.any(-1), as_tuple=True)
        for d in range(0, len(ci), bloc):
            i, v = ci[d:d + bloc], vi[d:d + bloc]
            n_i, p_i = nc[i], pc[i]
            vv = normer(lot.C[v + 1] - p_i)
            nv = (n_i * vv).sum(-1)
            l, e = eclairement(p_i, lot.Lp[v + 1], lot.La[v + 1], lot.mu, lot.I0)
            nl = (l * n_i[:, None]).sum(-1).clamp_min(0)
            ok = lot.oka[i, v] & (nl > 0.05)
            y3 = _sans_rebond(lot.Ya[i, v] / e[..., None], retour[i, v + 1] / e[..., None], nl, ok)
            y = luminance(y3)
            w0 = ok.float()
            w = w0
            plancher = (0.01 * (y * w0).sum(-1) / w0.sum(-1).clamp_min(1) + 2e-4)[:, None]
            for _ in range(5):
                rho = (w * nl * y).sum(-1) / (w * nl * nl).sum(-1).clamp_min(1e-6)
                w = _poids_robuste(y - rho[:, None] * nl, w0, plancher)
            rho3 = ((w * nl)[..., None] * y3).sum(1) / (w * nl * nl).sum(-1).clamp_min(1e-6)[:, None]
            ex3 = y3 - rho3[:, None] * nl[..., None]
            h = normer(l + vv[:, None])
            angle = torch.rad2deg(torch.acos((h * n_i[:, None]).sum(-1).clamp(-1, 1)))
            ex = luminance(ex3)
            m = ex * 4 * nv.clamp_min(0.05)[:, None] / F0
            for cumul, x in zip((t_tot, s_tot, y_tot, nl_tot), _tranches(angle, w0, m, y, nl)):
                cumul.index_add_(0, i, x)
            ex_tot.index_add_(0, i, _exces_colore(ex3, ex, m, luminance(rho3)[:, None] * nl, ok))
            niveaux[i, v + 1] = luminance(rho3)
            pv[i, v + 1] = (w0.sum(-1) > 4).float()
            cv[i, v + 1] = nv

    profil = lambda s, t: torch.cat([_comprimer(s / t.clamp_min(0.05)) * (t > 0.05), torch.log1p(t)], 1)
    # Stabilité de la base diffuse entre les vues : un métal n'en a pas, donc elle change avec la vue
    lv = torch.log(niveaux.clamp_min(1e-4))
    nb = pv.sum(1).clamp_min(1)
    moy = (lv * pv).sum(1) / nb
    ecart = ((lv - moy[:, None]) ** 2 * pv).sum(1).div(nb).sqrt()
    mini = torch.where(pv > 0, lv, lv.new_tensor(3.0)).amin(1).clamp(max=1.0)
    cmoy = (cv * pv).sum(1) / nb
    pente = ((lv - moy[:, None]) * (cv - cmoy[:, None]) * pv).sum(1) / (((cv - cmoy[:, None]) ** 2 * pv).sum(1) + 0.05)
    # Réflectance totale selon l'angle, rapportée à la base : utile quand un lobe large se confond avec le diffus
    allure = (torch.log((y_tot / nl_tot.clamp_min(1e-4)).clamp_min(1e-4)) - moy[:, None]).clamp(-3, 5) * (t_tot > 0.05)
    profil_tot = profil(s_tot, t_tot)

    ici = lot.gardees[0] if getattr(lot, "gardees", None) is not None else slice(None)  # lampes écartées par `labo.jetons.proches`
    direct = eclairement(pc, lot.Lp[0], lot.La[0], lot.mu, lot.I0)[1][:, ici].mean(1)
    cavite = torch.stack([ferme, torch.log1p(20 * math.pi * luminance(retour[:, 0, ici].mean(1)) / direct)], 1)
    fins = lot.P.new_zeros(n_c, 2 * n_b)  # remplis par `centrer`
    log_rgb = torch.log(rgb_c.clamp_min(1e-4))
    force = luminance(ex_tot[:, :3])
    teinte = torch.log(ex_tot[:, :3].clamp_min(1e-5)) - torch.log(force.clamp_min(1e-5))[:, None]
    sur = (force / (force + 0.02))[:, None]
    vc = normer(lot.C[0] - pc)
    xyz = pc - pc.mean(0)
    taille = xyz.norm(dim=-1).quantile(0.9).clamp_min(1.0)
    canaux = torch.cat([
        cavite, fins, texture(relief, lot), allure, profil_tot, profil(s_ref, t_ref), teinte.clamp(-2, 2) * sur, sur,                       # T + 7B + 4
        torch.stack([_comprimer(10 * residu_c), conf_c, moy, ecart, mini, pente.clamp(-3, 3), torch.log(nb),
                     (nc * vc).sum(-1), (nc * lisse_c).sum(-1).clamp(-1, 1).neg() + 1], 1),                # 9
        lisse_c @ lot.axes, xyz @ lot.axes / taille,                                                       # 6
        pc.new_full((n_c, 1), max(-1.0, min(1.0, math.log(lot.pas * lot.q / 0.5)))),                                # 1
    ], 1)
    return centrer([canaux])[0], relief, log_rgb
