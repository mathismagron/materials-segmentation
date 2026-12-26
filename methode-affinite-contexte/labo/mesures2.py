"""Mesures en plus des 119 canaux, lues sur le même `Lot` que `affinite_contexte/descripteurs.py` : une vraie photo et une scène simulée se traitent pareil.

`mesures2(lot, noms)` rend [Nc, 2 n] : les `n` valeurs demandées, puis leurs `n` confiances entre 0 et 1. Une confiance de 0 veut dire « rien n'a été
vu », la valeur vaut alors 0. Seul ce qui sert aux noms demandés est calculé. Les fichiers de scènes ne portent que `RETENUES`, avec leurs noms.
Toutes les valeurs sont bornées. Aucune ne dépend du nombre ni de la place des LED : seuls comptent les angles.

Groupes (les noms sont dans `NOMS`) :
- couleur du reflet près du miroir : force de la couleur, écart à la médiane de la scène, écart à la couleur de la base (un métal teinte son reflet
  comme sa base, un plastique non), écart entre le pic étroit et le lobe large (vernis)
- forme du lobe : pic étroit contre ses alentours, largeur, rapport du reflet à la base, part des mesures qui brillent, pente avec l'angle entre lumière et vue
- hors du reflet : retour vers la lumière, vue rasante, éclairage rasant, ombres fines
- voisinage à pleine résolution, sur la vue de référence : ce qui change avec la LED sans changer avec l'albédo, à deux tailles, et grain du reflet
- anisotropie du lobe et décalage du pic par rapport au miroir
"""

import math

import torch

from affinite_contexte.descripteurs import (F0, RAYON_LISSAGE_MM, Lot, _flou, _sans_rebond, eclairement, lisser, luminance, normer, rebonds,
                                            stereophotometrie, _poids_robuste)

NOMS = ("chroma", "chroma_centre", "ecart_base", "pic_lobe", "teinte_r", "teinte_v", "teinte_b",
        "pic_alentour", "largeur", "spec_diffus", "frequence", "pente_d",
        "retour", "rasant", "eclairage_rasant", "micro_ombre",
        "grain_fin", "grain_large", "grain_reflet", "grain_reflet_large",
        "anisotropie", "decalage")
K = len(NOMS)
N_PLUS = 2 * K
# Celles qui passent le tri de `labo/trier_mesures.py` : écrites dans les fichiers de scènes, et lues par le réseau avec `--plus` sans noms
RETENUES = ("chroma", "ecart_base", "largeur", "frequence", "eclairage_rasant")
TEINTE_PLUS = tuple(NOMS.index(f"teinte_{c}") for c in "rvb")  # suivent la permutation des couleurs. Centrées, un blanc faux ne les change pas
# Les sommes dont chaque valeur a besoin
SOMMES = {"chroma": ("fin",), "chroma_centre": ("fin",), "ecart_base": ("fin",), "pic_lobe": ("pic", "lobe"), "teinte_r": ("fin",), "teinte_v": ("fin",),
          "teinte_b": ("fin",), "pic_alentour": ("a", "b"), "largeur": ("m2", "u2"), "spec_diffus": ("sd",), "frequence": ("freq",), "pente_d": ("fh", "fl"),
          "retour": ("rh", "rl"), "rasant": ("gh", "gl"), "eclairage_rasant": ("eh", "el"), "micro_ombre": ("mo",), "grain_fin": (), "grain_large": (),
          "grain_reflet": (), "grain_reflet_large": (), "anisotropie": ("ani",), "decalage": ("dec",)}
VOISINAGE = ("grain_fin", "grain_large", "grain_reflet", "grain_reflet_large")


def depuis_fichier(d, masque):
    """[2 K, H, W] à partir d'un fichier de scène : les valeurs qu'il porte à leur place, les autres sans confiance."""
    noms = list(d.get("plus_noms", NOMS))
    x = d["plus"].to(masque.device).float()
    places = [NOMS.index(n) for n in noms]
    plus = x.new_zeros(N_PLUS, *masque.shape)
    carte = x.new_zeros(N_PLUS, int(masque.sum()))
    carte[places + [K + i for i in places]] = x
    plus[:, masque] = carte
    return plus


def _log_teinte(x):
    """Couleur sans son niveau, en logarithme."""
    return torch.log(x.clamp_min(1e-5)) - torch.log(luminance(x).clamp_min(1e-5))[..., None]


def _mediane(v, ok):
    return torch.where(ok[:, None], v, torch.nan).nanmedian(0).values.nan_to_num(0.0)


def _sommes(veut, w, th, thd, nl, nv, y, s, S3, lumD, ht, cp, sp):
    """Sommes d'un paquet de mesures [M, L] : une ligne par pixel ou par couple (cellule, vue), à ajouter ensuite à sa cellule. `veut` : lesquelles."""
    mp = (s * 4 * nv / F0).clamp(0, 60)
    d = {}
    somme = lambda nom, p, *v: d.update({nom: p.sum(1), **{f"{nom}{i}": (p * x).sum(1) for i, x in enumerate(v)}})
    if veut & {"fin", "pic", "lobe"}:
        brille = (s * 4 * nv / F0 > 1) * (s / (s + lumD * nl + 1e-4)).clamp(0, 1) ** 3
        for nom, p in (("fin", th < 10), ("pic", th < 4), ("lobe", (th >= 8) & (th < 25))):
            if nom in veut:
                wt = w * p * brille
                d[nom] = wt.sum(1)
                d[f"{nom}_rvb"] = (wt[..., None] * S3).sum(1)
    if "a" in veut:
        somme("a", w * (th < 2.5), mp)
        somme("b", w * ((th >= 5) & (th < 15)), mp)
    if "m2" in veut:
        large = w * (th < 35)
        somme("m2", large * mp, th * th)
        somme("u2", large, th * th)
    if "sd" in veut:
        p8 = w * (th < 8)
        d["sd_s"], d["sd_d"], d["sd_n"], d["sd_k"] = (p8 * s.clamp_min(0)).sum(1), (p8 * lumD * nl).sum(1), (p8 * nl).sum(1), p8.sum(1)
    if "freq" in veut:
        p10 = w * (th < 10)
        d["freq_n"], d["freq_m"] = p10.sum(1), (p10 * (mp > 1)).sum(1)
    if "fh" in veut:
        somme("fh", w * (th < 15) * (thd > 12), mp)
        somme("fl", w * (th < 15) * (thd < 6), mp)
    q = (y / (nl.clamp_min(0.1) * lumD.clamp_min(1e-3))).clamp(0, 4)  # rapport à la base de la vue : 1 pour une surface mate
    loin = w * (nl > 0.2) * (th > 20)
    if "rh" in veut:
        somme("rh", loin * (thd < 6), q)
        somme("rl", loin * (thd > 12), q)
    if "gh" in veut:
        brut = (y / nl.clamp_min(0.1)).clamp(0, 10)  # sans la base : l'albédo est le même pour la cellule, la vue change
        somme("gh", loin * (th > 25) * (nv < 0.5), brut)
        somme("gl", loin * (th > 25) * (nv > 0.8), brut)
    if "eh" in veut:
        somme("eh", loin * (nl < 0.5), q)
        somme("el", loin * (nl > 0.75), q)
    if "mo" in veut:
        somme("mo", loin, (1 - q).clamp(0, 1))
    if "ani" in veut:
        pa = w * ((th > 5) & (th < 35))
        d["ani"], d["ani0"], d["ani1"] = (pa * mp).sum(1), (pa * mp * cp).sum(1), (pa * mp * sp).sum(1)
        d["uni"], d["uni0"], d["uni1"] = pa.sum(1), (pa * cp).sum(1), (pa * sp).sum(1)
    if "dec" in veut:
        pd = w * (th < 30)
        d["dec"], d["dec_h"], d["dnu"], d["dnu_h"] = (pd * mp).sum(1), ((pd * mp)[..., None] * ht).sum(1), pd.sum(1), (pd[..., None] * ht).sum(1)
    return d


def _angles(l, v, n, t1, t2):
    """`theta_h` et `theta_d` en degrés, composantes de `h` dans le plan tangent, cosinus et sinus du double azimut."""
    h = normer(l + v[:, None])
    th = torch.rad2deg(torch.acos((h * n[:, None]).sum(-1).clamp(-1, 1)))
    thd = torch.rad2deg(torch.acos((l * v[:, None]).sum(-1).clamp(-1, 1))) / 2
    ht = torch.stack([(h * t1[:, None]).sum(-1), (h * t2[:, None]).sum(-1)], -1)
    r2 = (ht * ht).sum(-1).clamp_min(1e-8)
    cp, sp = (ht[..., 0] ** 2 - ht[..., 1] ** 2) / r2, 2 * ht[..., 0] * ht[..., 1] / r2
    return th, thd, ht, cp, sp


def _repere(lot, n):
    t1 = normer(lot.axes[:, 0] - (n @ lot.axes[:, 0])[:, None] * n)
    return t1, torch.linalg.cross(n, t1)


def _voisinage(lot, e, ok, m, pres):
    """Variations locales à pleine résolution, sur la vue de référence : [Np, 4] et la part de LED qui ont servi, [Np, 4].

    `e` : écart relatif au modèle mat hors du reflet, divisé par l'albédo du pixel. `m` : reflet près du miroir. La variance locale de `e`
    sous chaque LED ne voit pas un motif imprimé, qui disparaît dans la division.
    """
    Np, L = e.shape
    sortie, poids = e.new_zeros(Np, 4), e.new_zeros(Np, 4)
    for d in range(0, L, 10):
        t = slice(d, min(d + 10, L))
        k = ok[:, t].float()
        kp = pres[:, t].float()
        for j, sigma in enumerate((1.2, 3.5)):
            f = lisser(torch.cat([k, k * e[:, t], k * e[:, t] ** 2], 1), lot, sigma).split(k.shape[1], 1)
            n_, m1 = f[0], f[1] / f[0].clamp_min(1e-4)
            var = (f[2] / f[0].clamp_min(1e-4) - m1 * m1).clamp_min(0)
            poids[:, j] += (k * (n_ > 0.3)).sum(1)
            sortie[:, j] += (k * (n_ > 0.3) * var.sqrt()).sum(1)
            f = lisser(torch.cat([kp, kp * m[:, t]], 1), lot, sigma).split(kp.shape[1], 1)
            mm = f[1] / f[0].clamp_min(1e-4)
            r = ((m[:, t] - mm).abs() / (mm + 1)).clamp(0, 3)
            p = kp * (f[0] > 0.3)
            poids[:, 2 + j] += p.sum(1)
            sortie[:, 2 + j] += (p * r).sum(1)
    return sortie / poids.clamp_min(1), (poids / (poids + 4))


@torch.no_grad()
def mesures2(lot: Lot, noms=NOMS, bloc=40_000, deja=None):
    """[Nc, 2 n] : les valeurs des `noms` demandés, puis leurs confiances."""
    veut = {s for n in noms for s in SOMMES[n]}
    voisinage = bool(set(noms) & set(VOISINAGE))
    n_px, n_c, L = len(lot.px), len(lot.grille), len(lot.mu)
    dev, P = lot.P.device, lot.P
    sigma = max(RAYON_LISSAGE_MM / lot.pas, 1.0)
    lisse = normer(lisser(lot.Ng, lot, sigma))
    ng = normer(lisser(lot.Ng, lot, 0.6))
    vue = normer(lot.C[0] - P)

    # Rebonds et normales : comme `descripteurs`
    i = torch.arange(0, n_px, max(1, n_px // 6000), device=dev)
    l, e = eclairement(P[i], lot.Lp[0], lot.La[0], lot.mu, lot.I0)
    nl = (l * ng[i][:, None]).sum(-1)
    q = torch.where((lot.ok[i] & (nl > 0.2))[..., None], lot.Y[i] / (e * nl.clamp_min(0.2))[..., None], torch.nan)
    albedo = (math.pi * q.nanmedian(1).values.nanmedian(0).values).nan_to_num(0.3).clamp(0.02, 0.9)
    retour = deja["retour"] if deja else rebonds(lot, albedo)[0]  # `deja` : ce que `descripteurs` a calculé sur ce même lot
    assert not deja or deja["bloc"] == bloc

    cumul = {}

    def ajouter(cellules, d):
        for k, v in d.items():
            if k not in cumul:
                cumul[k] = v.new_zeros(n_c, *v.shape[1:])
            cumul[k].index_add_(0, cellules, v)

    nu = P.new_zeros(n_px, 3)
    base_c = P.new_zeros(n_c, 3)
    ecart_px, ok_px, m_px, pres_px = (P.new_zeros(n_px if voisinage else 1, L) for _ in range(4))
    for d in range(0, n_px, bloc):
        t = slice(d, min(d + bloc, n_px))
        l, e = eclairement(P[t], lot.Lp[0], lot.La[0], lot.mu, lot.I0)
        nl0 = (l * ng[t][:, None]).sum(-1)
        ok = lot.ok[t] & (nl0 > 0.05)
        y3 = _sans_rebond(lot.Y[t] / e[..., None], retour[lot.cellule[t], 0] / e[..., None], nl0.clamp_min(0), ok)
        y = luminance(y3)
        b, w, r = deja["pixels"][d] if deja else stereophotometrie(y, l, ok, ng[t])
        n_ps = b / b.norm(dim=-1).clamp_min(1e-8)[:, None]
        cos = (n_ps * ng[t]).sum(-1)
        c = torch.sigmoid((0.12 - r) / 0.03) * torch.sigmoid((cos - 0.82) / 0.03) * (ok.sum(-1) >= 6)
        n = normer(c[:, None] * n_ps + (1 - c[:, None]) * ng[t])
        nl = (l * n[:, None]).sum(-1).clamp_min(0)
        w = w * (nl > 0.05)
        den = (w * nl * nl).sum(-1).clamp_min(1e-6)
        rho3 = ((w * nl)[..., None] * y3).sum(1) / den[:, None]
        S3 = y3 - rho3[:, None] * nl[..., None]
        s = luminance(S3)
        nv = (n * vue[t]).sum(-1).clamp_min(0.05)
        lumD = luminance(rho3).clamp_min(0)[:, None]
        th, thd, ht, cp, sp = _angles(l, vue[t], n, *_repere(lot, n))
        nu[t] = b
        base_c.index_add_(0, lot.cellule[t], rho3)
        ajouter(lot.cellule[t], _sommes(veut, ok.float(), th, thd, nl, nv[:, None], y, s, S3, lumD, ht, cp, sp))
        if not voisinage:
            continue
        hors = ok & (th > 20) & (nl > 0.2)
        rho = luminance(rho3).clamp_min(1e-3)[:, None]
        ecart_px[t] = ((y - rho * nl) / rho).clamp(-2, 2)
        ok_px[t] = hors
        pres = ok & (th < 12)
        m_px[t] = torch.where(pres, (s * 4 * nv[:, None] / F0).clamp(0, 60), 0.0)
        pres_px[t] = pres
    poids = P.new_zeros(n_c).index_add_(0, lot.cellule, torch.ones(n_px, device=dev))
    base_c = base_c / poids[:, None].clamp_min(1)

    # Autres vues, à la cellule, avec la normale moyenne des pixels
    nc = normer(P.new_zeros(n_c, 3).index_add_(0, lot.cellule, nu) / poids[:, None].clamp_min(1))
    if len(lot.C) > 1:
        ci, vi = torch.nonzero(lot.oka.any(-1), as_tuple=True)
        for d in range(0, len(ci), bloc):
            i, v = ci[d:d + bloc], vi[d:d + bloc]
            n_i, p_i = nc[i], P[lot.rep[i]]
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
            S3 = y3 - rho3[:, None] * nl[..., None]
            th, thd, ht, cp, sp = _angles(l, vv, n_i, *_repere(lot, n_i))
            ajouter(i, _sommes(veut, w0, th, thd, nl, nv.clamp_min(0.05)[:, None], y, luminance(S3), S3, luminance(rho3).clamp_min(0)[:, None], ht, cp, sp))

    vois = vois_c = None
    if voisinage:  # à pleine résolution, sur la vue de référence
        v, k = _voisinage(lot, ecart_px, ok_px > 0, m_px, pres_px > 0)
        par_cellule = lambda x: x.new_zeros(n_c, x.shape[1]).index_add_(0, lot.cellule, x) / poids[:, None].clamp_min(1)
        v, vois_c = par_cellule(v * k), par_cellule(k)
        vois = v / vois_c.clamp_min(1e-4)
    return _valeurs(noms, cumul, base_c, vois, vois_c)


def _valeurs(noms, c, base, vois, vois_c):
    """Des sommes aux valeurs bornées et à leurs confiances."""
    assez = lambda n, a=3.0: n / (n + a)
    moy = lambda nom: c[f"{nom}0"] / c[nom].clamp_min(1e-6)
    teintes = {}

    def teinte(nom):
        """Couleur du reflet moyen d'un groupe de mesures, et sa confiance."""
        if nom not in teintes:
            force = luminance(c[f"{nom}_rvb"]).clamp_min(0)
            teintes[nom] = (_log_teinte(c[f"{nom}_rvb"]), force / (force + 0.02) * (c[nom] > 1e-6))
        return teintes[nom]

    def centree():
        t, k = teinte("fin")
        return t - _mediane(t, k > 0.5), k

    def ecart_base():
        t, k = teinte("fin")
        lumD = luminance(base).clamp_min(0)
        return (t - _log_teinte(base)).norm(dim=1).clamp(max=3), k * lumD / (lumD + 0.01)

    def rapport(a, b):
        return torch.log((moy(a) + 0.02) / (moy(b) + 0.02)).clamp(-2, 2), torch.minimum(assez(c[a]), assez(c[b]))

    def differences(a, b):
        return torch.log1p(moy(a)) - torch.log1p(moy(b)), torch.minimum(assez(c[a]), assez(c[b]))

    def spec_diffus():
        plancher = 1e-3 * c["sd_n"] + 1e-9
        return torch.log((c["sd_s"] + plancher) / (c["sd_d"] + plancher)).clamp(-4, 4), assez(c["sd_k"])

    def anisotropie():
        a = torch.stack([c[f"ani{i}"] / c["ani"].clamp_min(1e-6) - c[f"uni{i}"] / c["uni"].clamp_min(1e-6) for i in (0, 1)], 1)
        return a.norm(dim=1).clamp(max=1.5), assez(c["ani"]) * assez(c["uni"], 10)

    def decalage():
        h = c["dec_h"] / c["dec"].clamp_min(1e-6)[:, None] - c["dnu_h"] / c["dnu"].clamp_min(1e-6)[:, None]
        return (10 * h.norm(dim=1)).clamp(max=3), assez(c["dec"]) * assez(c["dnu"], 10)

    faire = {
        "chroma": lambda: (teinte("fin")[0].norm(dim=1).clamp(max=3), teinte("fin")[1]),
        "chroma_centre": lambda: (centree()[0].norm(dim=1).clamp(max=3), centree()[1]),
        "ecart_base": ecart_base,
        "pic_lobe": lambda: ((teinte("pic")[0] - teinte("lobe")[0]).norm(dim=1).clamp(max=3), torch.minimum(teinte("pic")[1], teinte("lobe")[1])),
        **{f"teinte_{x}": (lambda j=j: (centree()[0][:, j].clamp(-2, 2), centree()[1])) for j, x in enumerate("rvb")},
        "pic_alentour": lambda: differences("a", "b"),
        "largeur": lambda: ((moy("m2") / moy("u2").clamp_min(1)).clamp(max=3), assez(c["m2"]) * assez(c["u2"], 10)),
        "spec_diffus": spec_diffus,
        "frequence": lambda: (c["freq_m"] / c["freq_n"].clamp_min(1e-6), assez(c["freq_n"])),
        "pente_d": lambda: differences("fh", "fl"),
        "retour": lambda: rapport("rh", "rl"),
        "rasant": lambda: rapport("gh", "gl"),
        "eclairage_rasant": lambda: rapport("eh", "el"),
        "micro_ombre": lambda: (moy("mo"), assez(c["mo"])),
        **{n: (lambda j=j: (vois[:, j].clamp(max=2), vois_c[:, j])) for j, n in enumerate(VOISINAGE)},
        "anisotropie": anisotropie,
        "decalage": decalage,
    }
    val, conf = [], []
    for nom in noms:
        v, k = faire[nom]()
        k = torch.where(k > 1e-6, k, 0).nan_to_num(0)
        val.append(torch.where(k > 0, v, 0).nan_to_num(0)), conf.append(k)
    return torch.stack(val + conf, 1)
