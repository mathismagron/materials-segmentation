"""Des scènes au format 2 aux mesures que lit le réseau, sans image et sans processeur : le traceur (`traceur.py`) suivi de la même extraction que les vraies photos.

`mesurer` suit pas à pas `affinite_contexte/extraction.py` : mêmes pixels, mêmes cellules, mêmes drapeaux d'ombre, mêmes rayons de rebond. Les défauts de prise de vue
(`Prise`) entrent là où ils naissent : dans la caméra, dans le maillage donné, sur la LED ou sur le capteur, jamais après coup sur les descripteurs.
"""

import functools
import math
from dataclasses import dataclass, field

import numpy as np
import torch

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.descripteurs import Lot
from affinite_contexte.extraction import CELLULES_MAX, MARGE, SATURATION
from labo.sim2 import debruit
from labo.sim2 import traceur as T

DEV = "cuda"
BLOC_REBOND, RAYONS_REBOND = 4, 24


@dataclass
class Prise:
    """Une prise de vue. Les valeurs par défaut sont parfaites."""

    gain: np.ndarray = None         # [L] ou [L, 3] facteur vrai de chaque LED, inconnu de la calibration
    teinte: np.ndarray = None       # [3] erreur de blanc
    bruit: tuple = (0.0, 0.0)       # variance = a + b I, comme le capteur de MARTINE
    bruit_couleur: tuple = (1.0, 1.0, 1.0)  # facteur de cette variance par couleur : le rouge de MARTINE est trois à quatre fois plus bruité que le vert (E263)
    flou: float = 0.0               # écart-type en pixels
    voile: float = 0.0              # part de l'image entière qui s'ajoute partout
    R: np.ndarray = None            # [V, 3, 3] caméras données, si elles diffèrent des vraies
    v: np.ndarray = None            # sommets du maillage donné, s'il diffère du vrai
    led_pos: np.ndarray = None      # [L, 3] LED données, dans le repère de la caméra
    led_axe: np.ndarray = None
    eteintes: np.ndarray = None     # [V, L] images manquantes
    grain_deg: float = None         # normales données lissées puis grenues, comme celles d'un scan fin. Rien : celles des facettes
    expo: float = 1.0               # exposition : ce qui dépasse 1 est coupé
    octets: float = None            # photo 8 bits, exposant de sa courbe
    facette: tuple = None           # (mm, degrés) : facettes d'un maillage reconstruit, chacune penchée au hasard
    graine: int = 0
    erreurs: dict = None            # gains par pose, éclairement lent, décalage commun des lampes (`erreurs.py`, E279)
    notes: dict = field(default_factory=dict)


def prise_de(desc, sc, geo):
    """La prise de vue imparfaite décrite par l'usine (`usine.prise_de_vue`)."""
    d = desc.get("prise") or {}
    h = np.random.default_rng(d.get("graine", 0))
    p = Prise(bruit=tuple(d.get("bruit", (0, 0))), bruit_couleur=tuple(d.get("bruit_couleur", (1.0, 1.0, 1.0))), flou=d.get("flou", 0.0), voile=d.get("voile", 0.0), graine=d.get("graine", 0), gain=d.get("gain"), teinte=d.get("teinte"),
              expo=d.get("expo", 1.0), octets=d.get("octets"), facette=(d["facette_mm"], d["facette_deg"]) if d.get("facette_mm") else None)
    R, V, L = np.array(desc["R"]), len(desc["C"]), len(desc["I0"])
    if d.get("recalage_px"):
        for k in range(V):
            w = h.normal(size=3) * d["recalage_px"] / desc["focale"]
            Q, T_ = np.linalg.qr(np.eye(3) + np.array([[0, -w[2], w[1]], [w[2], 0, -w[0]], [-w[1], w[0], 0]]))
            R[k] = R[k] @ Q @ np.diag(np.sign(np.diag(T_)))
        p.R = R
    if d.get("led_mm"):
        p.led_pos = np.array(desc["led_pos"]) + h.normal(size=(L, 3)) * d["led_mm"] / 3**0.5
        a = np.array(desc["led_axe"]) + h.normal(size=(L, 3)) * np.radians(d["led_deg"])
        p.led_axe = a / np.linalg.norm(a, axis=1, keepdims=True)
    if d.get("maillage_mm") or d.get("arrondi"):
        v, f, n = (np.asarray(geo[k]) for k in ("v", "f", "n"))
        v = v.astype(np.float64)
        if d.get("arrondi"):  # un scan arrondit les arêtes vives
            i = np.unique(np.round(v, 3), axis=0, return_inverse=True)[1].reshape(-1)
            for _ in range(d["arrondi"]):
                s, m = np.zeros((i.max() + 1, 3)), np.zeros(i.max() + 1)
                for a, b in ((0, 1), (1, 2), (2, 0)):
                    for x, y in ((a, b), (b, a)):
                        for c in range(3):
                            s[:, c] += np.bincount(i[f[:, x]], v[f[:, y], c], len(m))
                        m += np.bincount(i[f[:, x]], minlength=len(m))
                q = s / m[:, None].clip(1)
                d_ = np.clip(q[i] - v, -0.15, 0.15)
                v = v + 0.5 * d_
        if d.get("maillage_mm"):
            k = h.normal(size=(12, 3)) * 2 * math.pi / d["maillage_echelle"] / 1.7
            v = v + n * (d["maillage_mm"] * np.cos(v @ k.T + h.uniform(0, 2 * math.pi, 12)).sum(1) / math.sqrt(6))[:, None]
        p.v = v.astype(np.float32)
    p.grain_deg = d.get("grain_deg")
    if e := d.get("erreurs"):
        p.erreurs = e
        if e.get("commun_mm"):
            p.led_pos = (np.array(desc["led_pos"]) if p.led_pos is None else p.led_pos) + np.array(e["commun_mm"])
    if d.get("pannes"):
        p.eteintes = np.zeros((V, L), bool)
        for v_, l in d["pannes"]:
            p.eteintes[v_, l] = True
    return p


def _t(x, dtype=torch.float32):
    return torch.as_tensor(np.asarray(x), dtype=dtype, device=DEV)


def _monde(R, C, pos, axe):
    return C[:, None] + torch.einsum("vij,lj->vli", R, pos), torch.einsum("vij,lj->vli", R, axe)


def _lampes(desc, R, C, pos, axe):
    """Lampes de chaque vue dans le repère de l'objet : liées à la caméra, ou fixes dans la pièce (`appareils.py`)."""
    if desc.get("lampes_fixes"):
        return pos.expand(len(C), *pos.shape).clone(), axe.expand(len(C), *axe.shape).clone()
    return _monde(R, C, pos, axe)


def facettes(P, N, mm, deg, graine):
    """Normales d'un maillage reconstruit : la même erreur pour tous les points d'une facette de `mm`."""
    k = torch.floor(P / mm).long()
    u = ((k[:, 0] * 73856093) ^ (k[:, 1] * 19349663) ^ (k[:, 2] * 83492791) ^ (graine * 2654435761)) % 1_000_003
    table = torch.randn(4099, 3, generator=torch.Generator(P.device).manual_seed(graine + 9), device=P.device)
    return torch.nn.functional.normalize(N + math.tan(math.radians(deg)) / 1.177 * table[u % 4099], dim=1)


def eclaires(maille, sources, haut_sol, points, normales, bloc=4_000_000):
    """[N, LED] : devant la face, au-dessus du support et non occultée. `sources` : [L, 3] ou [N, L, 3]."""
    S = sources if sources.dim() == 3 else sources[None]
    l = S - points[:, None]
    d = l.norm(dim=-1)
    l = l / d[..., None]
    i, j = torch.nonzero(((l * normales[:, None]).sum(-1) > 0.02) & (S[..., 2] > haut_sol), as_tuple=True)
    ok = torch.zeros(l.shape[:2], dtype=torch.bool, device=DEV)
    for a in range(0, len(i), bloc):
        t = slice(a, a + bloc)
        ok[i[t], j[t]] = ~maille.occulte(points[i[t]] + 0.05 * normales[i[t]], l[i[t], j[t]], d[i[t], j[t]] - 0.5)
    return ok


def normales_scan(sc, maille, P, face, deg, graine, pente=False):
    """Ce que donne un scan fin : la vraie courbure entre les sommets, et un grain de quelques degrés d'un pixel à l'autre (5 à 10 sur `rock` et `moka_pot`)."""
    g = torch.Generator(DEV).manual_seed(graine + 5)
    s = maille.v[maille.f[face]]
    n = sc.N.torch().view(-1, 3)[maille.f[face]]
    w = torch.stack([torch.linalg.cross(s[:, (j + 1) % 3] - P, s[:, (j + 2) % 3] - P).norm(dim=1) for j in range(3)], 1)
    n = torch.nn.functional.normalize((n * w[..., None]).sum(1), dim=1)
    plat = maille.normales(face)
    if pente:  # le maillage donné est déformé : sa pente l'est aussi (E279). Avant, l'extraction recevait ici les normales du vrai
        n = torch.nn.functional.normalize(n + plat - sc.maillage_objet.normales(face), dim=1)
    n = torch.where((n * plat).sum(1, keepdim=True) < 0.3, plat, n)
    return torch.nn.functional.normalize(n + math.radians(deg) / 1.177 * torch.randn(n.shape, generator=g, device=DEV), dim=1)


def boite(sc, R, C, focale, c, W, H):
    """Rectangle de l'image qui contient l'objet (x0, x1, y0, y1) : aucun rayon ne le touche ailleurs."""
    x = (sc.maillage_objet.v - C) @ R
    if not bool((x[:, 2] > 1e-3).all()):
        return 0, W, 0, H
    p = focale * x[:, :2] / x[:, 2:]
    (u0, v0), (u1, v1) = p.amin(0).tolist(), p.amax(0).tolist()
    return (max(int(math.floor(u0 + c[0])) - 2, 0), min(int(math.ceil(u1 + c[0])) + 3, W),
            max(int(math.floor(v0 + c[1])) - 2, 0), min(int(math.ceil(v1 + c[1])) + 3, H))


def couverture(sc, R, C, focale, c, W, H, ech=9):
    """Masque de l'objet dans une vue : plus de la moitié du pixel le montre."""
    x0, x1, y0, y1 = boite(sc, R, C, focale, c, W, H)
    masque = torch.zeros(H, W, dtype=torch.bool, device=DEV)
    if x1 <= x0 or y1 <= y0:
        return masque
    y, x = torch.meshgrid(torch.arange(y0, y1, device=DEV), torch.arange(x0, x1, device=DEV), indexing="ij")
    k = torch.as_tensor(T.r2(ech), device=DEV) - 0.5
    p = torch.stack([x.reshape(-1), y.reshape(-1)], 1)[None].float() + k[:, None]
    d = torch.cat([(p - torch.tensor(c, device=DEV)) / focale, torch.ones_like(p[..., :1])], -1).reshape(-1, 3) @ R.T
    d = d / d.norm(dim=1, keepdim=True)
    i, _ = sc.maillage.premier(C.expand_as(d), d)
    masque[y0:y1, x0:x1] = (((i >= 0) & (i < sc.n_objet)).view(ech, y1 - y0, x1 - x0).float().mean(0)) > 0.5
    return masque


@torch.no_grad()
def mesurer(sc, reference=0, vues=None, spp=(48, 32), prise=None, brut=False, graine=0, remede=""):
    """Rend (Lot sur GPU, étiquette par cellule, face par cellule, renseignements de placement). `spp` : échantillons par pixel de référence, par cellule des autres vues.

    `remede` : contre le grain, noms joints par `+`. `debruit` filtre la seule lumière indirecte (`debruit.py`), `strate` répartit mieux les tirages, `adapte` donne les rayons en plus
    aux points les plus incertains au lieu du métal et des translucides."""
    desc, pr = sc.desc, prise or Prise()
    V = len(desc["C"])
    vues = list(vues) if vues is not None else [reference, *(k for k in range(V) if k != reference)]
    assert vues[0] == reference
    R, C = _t(desc["R"])[vues], _t(desc["C"])[vues]
    Rd = _t(pr.R)[vues] if pr.R is not None else R
    n, focale = desc["cote"], desc["focale"]
    W, H = desc.get("taille_image", [n, n])
    cx, cy = desc.get("centre_image", [n / 2 - 0.5, n / 2 - 0.5])
    pos, axe, mu, I0 = (_t(desc[k]) for k in ("led_pos", "led_axe", "mu", "I0"))
    Lp, La = _lampes(desc, R, C, pos, axe)
    Lpd, Lad = _lampes(desc, Rd, C, pos if pr.led_pos is None else _t(pr.led_pos), axe if pr.led_axe is None else _t(pr.led_axe))
    L = len(mu)
    if pr.v is None:
        donne = sc.maillage_objet
    else:  # un seul arbre par scène, pas un par vue de référence
        donne = pr.notes.setdefault("maillage", None) or T.Maillage(np.asarray(pr.v, np.float32), sc.faces_objet)
        pr.notes["maillage"] = donne
    haut_sol = float(donne.v[:, 2].min()) if desc.get("sol_connu", True) else -1e9
    masques = []
    for k, vue in enumerate(vues):
        if vue not in sc.masques:
            sc.masques[vue] = couverture(sc, R[k], C[k], focale, (cx, cy), W, H)
        masques.append(sc.masques[vue])

    # Pixels de la vue de référence
    m = masques[0]
    n_px = int(m.sum())
    if n_px < 400:
        return None
    q = max(1, math.ceil(math.sqrt(n_px / CELLULES_MAX)))
    yy, xx = torch.nonzero(m, as_tuple=True)
    y0, y1, x0, x1 = (max(int(yy.min()) - MARGE, 0), min(int(yy.max()) + 1 + MARGE, H), max(int(xx.min()) - MARGE, 0), min(int(xx.max()) + 1 + MARGE, W))
    h, w = -(-(y1 - y0) // q), -(-(x1 - x0) // q)
    py, px = yy - y0, xx - x0
    pix = torch.stack([xx, yy], 1).float()
    d = torch.cat([(pix - torch.tensor([cx, cy], device=DEV)) / focale, torch.ones(n_px, 1, device=DEV)], 1) @ Rd[0].T
    d = d / d.norm(dim=1, keepdim=True)
    face, t = donne.premier(C[0].expand_as(d), d)
    touche = face >= 0
    P = torch.where(touche[:, None], C[0] + d * torch.where(touche, t, 0.0)[:, None], 0.0)
    N = donne.normales(face.clamp_min(0)) if pr.grain_deg is None else normales_scan(sc, donne, P, face.clamp_min(0), pr.grain_deg, pr.graine, bool(pr.erreurs) and pr.v is not None)
    if pr.facette:
        N = facettes(P, N, *pr.facette, pr.graine)
    N = torch.where(touche[:, None], N, 0.0)
    N = torch.where((N * d).sum(1, keepdim=True) > 0, -N, N)

    echelle = _t(echelle_rvb())
    vrai = echelle * (_t(pr.teinte) if pr.teinte is not None else 1.0)
    gain = _t(pr.gain) if pr.gain is not None else torch.ones(L, device=DEV)
    gain = gain if gain.dim() == 2 else gain[:, None]
    a, b = pr.bruit
    g = torch.Generator(DEV).manual_seed(pr.graine)

    champ = None
    if pr.erreurs:
        from labo.sim2.erreurs import Champ

        champ, pose = Champ(pr.erreurs, V, L, DEV), torch.as_tensor(vues, device=DEV)

    def capteur(rad, variance, ou, vue):
        """De la radiance à la valeur lue, et le drapeau « non saturé ». `ou` [n, 3] : le point vu, `vue` [n] : son rang dans `vues`."""
        I = rad * gain * vrai * pr.expo
        if champ is not None:
            I = I * torch.exp(champ(ou, pose[vue]))[..., None]
        if a or b:
            I = I + ((a + b * I.clamp_min(0)) * variance * _t(pr.bruit_couleur)).sqrt() * torch.randn(I.shape, generator=g, device=DEV)
        I = I.clamp(max=1.0)
        if pr.octets:
            I = (torch.round(I.clamp_min(0) ** (1 / pr.octets) * 255) / 255) ** pr.octets
        return I / pr.expo, I.amax(-1) < SATURATION

    noms = set(filter(None, remede.split("+")))
    assert noms <= {"debruit", "strate", "adapte"}, remede
    lisser = "debruit" in noms
    camera = dict(R=R, C=C, focale=focale, centre=(cx, cy), led_p=Lp, led_a=La, mu=mu, I0=I0, flou=pr.flou, strate="strate" in noms, separer=lisser, adapte=0.25 if "adapte" in noms else 0.0)
    if mesuree := any("mesuree" in x for x in desc["mats"]):  # vraies matières : mates pour le traceur, puis corrigées pixel par pixel
        from labo.sim2 import mesurees

        mesurees.preparer(sc)
        corriger = functools.partial(mesurees.facteur, sc, R, C, focale, (cx, cy), Lp, flou=pr.flou)
    mm_px = float(t[touche].median()) / focale  # taille d'un pixel sur l'objet
    plate = torch.where(touche[:, None], donne.normales(face.clamp_min(0)), 0.0) if lisser else None  # sans le grain du scan : elle ne sert que de guide au filtre
    matiere = torch.where(touche, sc.matiere[face.clamp_min(0)], -1) if lisser else None
    lu = T.tracer_net(sc, pixels=pix, vue=torch.zeros(n_px, dtype=torch.long), spp=spp[0], graine=graine, **camera)
    rad = lu[0]
    if lisser:
        _, A, B, alb, _ = lu
        rad = rad + debruit.indirect(A[:, None], B[:, None], alb[:, None], py * (x1 - x0) + px, (y1 - y0, x1 - x0), P, plate, matiere, mm_px)[:, 0]
    if mesuree:
        rad = rad * corriger(pix, torch.zeros(n_px, dtype=torch.long), graine=graine)
    if pr.voile:
        rad = rad + pr.voile * rad.sum(0) / (W * H) * 4  # la lumière parasite vient d'une zone large autour de l'objet, pas du cadre entier
    mes, sain = capteur(rad, 1.0, P, torch.zeros(n_px, dtype=torch.long, device=DEV))
    ok = eclaires(donne, Lpd[0], haut_sol, P, N) & touche[:, None] & sain

    # Cellules : le pixel touché le plus proche du centre du bloc
    code = (py // q) * w + px // q
    c = (q - 1) / 2
    ecart = (py % q - c) ** 2 + (px % q - c) ** 2 + 1e6 * ~touche
    ordre = torch.argsort(ecart, stable=True)
    ordre = ordre[torch.argsort(code[ordre], stable=True)]
    grille, cellule, compte = code.unique(return_inverse=True, return_counts=True)
    rep = ordre[torch.cat([compte.new_zeros(1), compte.cumsum(0)[:-1]])]
    pc, nc, tc = P[rep], N[rep], touche[rep]

    # Autres vues, au point du centre
    A = len(vues) - 1
    ci, vi, uv = [], [], []
    for k in range(1, len(vues)):
        x = (pc - C[k]) @ Rd[k]
        u, r = focale * x[:, 0] / x[:, 2] + cx, focale * x[:, 1] / x[:, 2] + cy
        vers = C[k] - pc
        dist = vers.norm(dim=1)
        vers = vers / dist[:, None]
        vis = tc & (x[:, 2] > 0) & ((vers * nc).sum(1) > 0.05) & (u >= 1) & (u < W - 2) & (r >= 1) & (r < H - 2)
        i = torch.nonzero(vis)[:, 0]
        ui, ri = u[i].floor().long(), r[i].floor().long()
        z = masques[k]
        i = i[z[ri, ui] & z[ri, ui + 1] & z[ri + 1, ui] & z[ri + 1, ui + 1]]
        i = i[~donne.occulte(pc[i] + 0.05 * nc[i], vers[i], dist[i] - 0.5)]
        ci.append(i), vi.append(torch.full_like(i, k)), uv.append(torch.stack([u[i], r[i]], 1))
    vide = torch.zeros(0, dtype=torch.long, device=DEV)
    ci, vi, uv = torch.cat([vide, *ci]), torch.cat([vide, *vi]), torch.cat([torch.zeros(0, 2, device=DEV), *uv])
    Ya = torch.zeros(len(rep), A, L, 3, device=DEV, dtype=torch.float16)
    oka = torch.zeros(len(rep), A, L, dtype=torch.bool, device=DEV)
    if len(ci):
        f, I, sain = uv - uv.floor(), 0.0, True
        voisins = ((0, 0), (1, 0), (0, 1), (1, 1))  # les quatre pixels voisins un par un : une mesure est rejetée dès que l'un d'eux sature
        lus = [T.tracer_net(sc, pixels=uv.floor() + uv.new_tensor([dx, dy]), vue=vi, spp=max(1, spp[1] // 4), graine=graine + 1 + dx + 2 * dy, bilineaire=q > 1, bloc=q, **camera) for dx, dy in voisins]
        if lisser:  # une vue après l'autre, sur la grille des cellules
            D, A, B, alb = (torch.stack([x[k] for x in lus], 1) for k in range(4))
            for k in range(1, len(vues)):
                m_ = torch.nonzero(vi == k)[:, 0]
                if len(m_):
                    r_ = rep[ci[m_]]
                    D[m_] += debruit.indirect(A[m_], B[m_], alb[m_], grille[ci[m_]], (h, w), pc[ci[m_]], plate[r_], matiere[r_], mm_px * q)
        if mesuree:  # un facteur par cellule et par vue, sur la zone que moyennent les quatre lectures
            fm = corriger(uv + ((q - 1) / 2 - q // 2), vi, q=q, graine=graine + 1)
        for j, (dx, dy) in enumerate(voisins):
            rad = D[:, j] if lisser else lus[j][0]
            if mesuree:
                rad = rad * fm
            if pr.voile:
                somme = rad.new_zeros(len(vues), L, 3).index_add_(0, vi, rad)
                rad = rad + (pr.voile * 4 * q * q / (W * H) * somme)[vi]
            x, s = capteur(rad, 1 / q**2, pc[ci], vi)
            I, sain = I + x * ((1 - dx - f[:, 0]).abs() * (1 - dy - f[:, 1]).abs())[:, None, None], sain & s
        Ya[ci, vi - 1] = (I / echelle).half()
        okv = eclaires(donne, Lpd[vi], haut_sol, pc[ci], nc[ci]) & sain
        oka[ci, vi - 1] = okv
    if pr.eteintes is not None:
        noir = torch.as_tensor(np.asarray(pr.eteintes), device=DEV)[vues]
        ok &= ~noir[0]
        oka &= ~noir[1:]

    # Rebonds : ce que l'extraction calcule pour retirer la lumière que l'objet se renvoie
    pas = BLOC_REBOND
    case = (grille // w // pas) * -(-w // pas) + grille % w // pas
    cases, bloc, nb = case.unique(return_inverse=True, return_counts=True)
    prem = torch.argsort(bloc, stable=True)[torch.cat([nb.new_zeros(1), nb.cumsum(0)[:-1]])]
    p, nn = pc[prem], nc[prem]
    gr = torch.Generator(DEV).manual_seed(0)
    s = torch.randn(len(prem), RAYONS_REBOND, 3, generator=gr, device=DEV)
    s = nn[:, None] + 0.999 * s / s.norm(dim=2, keepdim=True)
    s = (s / s.norm(dim=2, keepdim=True)).reshape(-1, 3)
    o = (p + 0.05 * nn).repeat_interleave(RAYONS_REBOND, 0)
    fr, tr = donne.premier(o, s)
    i = torch.nonzero((fr >= 0) & (tr > 0.05))[:, 0]
    ferme = torch.bincount(i // RAYONS_REBOND, minlength=len(prem)).float() / RAYONS_REBOND
    z = o[i] + s[i] * tr[i, None]
    mm = donne.normales(fr[i])
    mm = torch.where((mm * s[i]).sum(1, keepdim=True) > 0, -mm, mm)
    x = (z - C[0]) @ Rd[0]
    u = ((focale * x[:, 0] / x[:, 2] + cx + 0.5 - x0) / q).floor().long()
    r = ((focale * x[:, 1] / x[:, 2] + cy + 0.5 - y0) / q).floor().long()
    dedans = (u >= 0) & (u < w) & (r >= 0) & (r < h)
    table = torch.full((h * w,), -1, dtype=torch.long, device=DEV)
    table[grille] = torch.arange(len(grille), device=DEV)
    cel = torch.where(dedans, table[torch.where(dedans, r * w + u, 0)], -1)
    loin = (pc[cel.clamp_min(0)] - z).norm(dim=1) >= 5 * q * x[:, 2] / focale
    cel = torch.where(loin, -1, cel)
    touchees = torch.full((len(o),), -1, dtype=torch.long, device=DEV)
    touchees[i] = cel
    cache = cel < 0
    i, z, mm = i[cache], z[cache], mm[cache]
    recu = torch.zeros(len(prem), len(vues) * L, device=DEV)
    if len(i):
        S, X = Lpd.reshape(-1, 3), Lad.reshape(-1, 3)
        vu = eclaires(donne, S, haut_sol, z, mm)
        l = S[None] - z[:, None]
        r2 = (l * l).sum(-1)
        l = l / r2.sqrt()[..., None]
        e = I0.repeat(len(vues)) * (-(l * X).sum(-1)).clamp_min(0) ** mu.repeat(len(vues)) / r2
        recu.index_add_(0, i // RAYONS_REBOND, e * vu * (l * mm[:, None]).sum(-1).clamp_min(0))
    recu = recu.view(len(prem), len(vues), L) / RAYONS_REBOND / math.pi

    lot = Lot(H=h, W=w, q=q, pas=float(t[touche].median()) / focale, px=py * w * q + px, cellule=cellule, grille=grille, rep=rep, P=P, Ng=N, Y=mes / echelle, ok=ok,
              Ya=Ya.float(), oka=oka, C=C, Lp=Lpd, La=Lad, mu=mu, I0=I0, axes=Rd[0], cases=cases, recu=recu, ferme=ferme, touchees=touchees.view(len(prem), RAYONS_REBOND))
    vraie = face
    if pr.v is not None:  # la vérité vient du vrai maillage : sur le maillage donné, abîmé, une doublure peut traverser l'empeigne
        d = torch.cat([(pix - torch.tensor([cx, cy], device=DEV)) / focale, torch.ones(n_px, 1, device=DEV)], 1) @ R[0].T
        vraie, _ = sc.maillage_objet.premier(C[0].expand_as(d), d / d.norm(dim=1, keepdim=True))
    lot.e_px = torch.where(touche & (vraie >= 0), sc.etiquettes[vraie.clamp_min(0)], -1)  # la matière de chaque pixel, plus fine que celle de sa cellule
    etiq = lot.e_px[rep]
    place = {"forme": np.array([h, w, q]), "origine": np.array([y0, x0]), "cellules": grille.cpu().numpy()}
    return lot, etiq, face[rep], place
