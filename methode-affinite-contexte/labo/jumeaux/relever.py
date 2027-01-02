"""E258 : la copie simulée de chaque photo d'un vrai objet.

    python -m labo.jumeaux.relever <jeu> <objet> <tier> <sortie> --refs 0,43,69 [--versions A,B,C] [--pas 0.2] [--reglage 4]

1. Le reflet de chaque matière se règle sur quelques poses et les lampes paires (`regler`). La couleur et le relief de chaque pixel se lisent en même temps, par rendu inverse : on soustrait le reflet et la lumière
   renvoyée par l'objet, tels que le traceur les calcule, puis on résout l'albédo et la normale (`relever`).
2. Jugement : mêmes relevés sur les lampes paires, erreur sur les lampes impaires.
3. Chaque photo utile à la chaîne (les références et leurs vues voisines) est refaite, avec le grain et le flou de l'appareil, et rangée comme une photo (`lire.py`).
"""

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.lecture import choisir_vues
from labo.jumeaux.lire import ecrire
from labo.jumeaux.objet import DEV, Objet, t

FLOU, BRUIT = 0.45, ((5e-9, 3e-10, 1.3e-9), (4e-5, 1.2e-5, 1.85e-5))  # variance a + b I du capteur de MARTINE, par couleur, lue par `labo.jumeaux.bruit` sur `moka_pot` et `rock` : le rouge est le plus bruité
# Chaque copie dit d'où viennent la couleur, le relief et le reflet. photo : lu pixel par pixel. uni : une couleur par matière (`unir`). maille : le maillage seul. usine : une matière de nos lois
VERSIONS = {"A": ("photo", "photo", "regle"), "B": ("photo", "maille", "regle"), "C": ("uni", "photo", "regle"), "D": ("uni", "usine", "usine"), "E": ("photo", "photo", "usine"), "F": ("uni", "usine", "regle"),
            "I": ("photo", "usine", "usine"),
            "G": ("uni", "mesuree", "mesuree"), "H": ("photo", "mesuree", "mesuree"), "J": ("clarte", "photo", "regle"), "K": ("teinte", "photo", "regle"), "L": ("lisse", "photo", "regle"), "M": ("fin", "photo", "regle"), "N": ("uni", "mesuree", "regle"), "P": ("photo", "photo", "unique"), "Q": ("uni", "photo", "usine"), "R": ("uni", "photo", "mesuree"),
            "S": ("uni", "voisine", "voisine"),
            "T": ("uni", "btf", "btf")}  # T : nos lois, où toute étoffe, tout cuir, toute pierre, tout bois et tout papier est une vraie matière mesurée (`mesurees.py`), comme dans nos lots d'apprentissage  # G : la copie D, avec la loi du relief mesurée sur de vraies matières (E260)
# Matière annoncée par l'annotation -> sorte de nos lois (`labo.sim2.matieres.SORTES`), premier mot trouvé
SORTES = (("aluminium", "metal:aluminium"), ("laiton", "metal:laiton"), ("bronze", "metal:bronze"), ("dorure", "metal:or"), ("couche_verte", "pierre_brute"), ("marbre", "pierre_polie"), ("peinture", "laque"), ("bois_laque", "bois_verni"),
          ("bois", "bois_brut"), ("ceramique", "email"), ("plastique_noir", "plastique_satine"), ("film", "plastique_satine"), ("plastique", "plastique_satine"), ("mousse", "mousse"), ("caoutchouc", "caoutchouc"), ("daim", "daim"),
          ("similicuir", "cuir_graine"), ("cuir", "cuir_lisse"), ("paillettes", "plastique_brillant"), ("cire", "cire"), ("papier", "papier"), ("rock", "pierre_brute"), ("lego", "plastique_brillant"),
          ("tissu", "tissu"), ("bande", "tissu"), ("maille", "tissu"), ("lacet", "tissu"), ("ruban", "tissu"), ("doublure", "tissu"), ("incertain", "plastique_mat"))
# log r1, log(r2 / r1), poids du second lobe, log F0, rugosité du diffus, duvet, rugosité du duvet, vernis
BAS = np.array([math.log(0.05), math.log(1.1), 0.0, math.log(0.01), 0.0, 0.0, 0.2, 0.0])
HAUT = np.array([math.log(1.0), math.log(6.0), 0.95, math.log(0.10), 1.0, 0.6, 0.8, 0.0])  # F0 jusqu'à 0,30 essayé au second tour du juge : rien de gagné, et l'émail de `plate` délavé (E259)
BAS_M = np.array([math.log(0.04), math.log(1.1), 0.0, math.log(0.10), 0.0, 0.0, 0.4, 0.0])
HAUT_M = np.array([math.log(0.7), math.log(8.0), 0.9, math.log(0.98), 0.0, 0.0, 0.4, 0.0])


def lum(x):
    return x.mean(-1)


def matieres(o, q, teinte):
    L = []
    for i in range(o.K):
        r1 = math.exp(q[i, 0])
        f0 = math.exp(q[i, 3]) * (teinte[i] if o.metal[i] else np.ones(3))
        L.append({"metal": bool(o.metal[i]), "r1": r1, "r2": min(1.0, r1 * math.exp(q[i, 1])), "w2": float(q[i, 2]), "f0": np.clip(f0, 0.004, 0.98), "sigma": float(q[i, 4]), "sheen": float(q[i, 5]), "sheen_r": float(q[i, 6]),
                  "vernis": float(q[i, 7])})
    return L


def poids_mesures(I, S0, ok, plancher):
    """Poids de chaque mesure : bruit relatif de 4 %, et un reflet calculé à 30 % près."""
    s = 0.04 * I.clamp_min(0) + 0.30 * S0 + plancher
    return ok / s**2


def voisine(v, x):
    """Normale médiane sur 3 x 3 pixels de la même matière, ou rien si la vue n'est lue que sur des pixels épars."""
    c = v["cadre"]
    h, w = c[1] - c[0], c[3] - c[2]
    if len(v["pix"]) < 0.02 * h * w or "y" not in v or len(v["pix"]) in (14_000, 42_000):
        return None
    i = torch.as_tensor((v["y"] - c[0]) * w + v["x"] - c[2], device=DEV)
    t_ = torch.full((3, h * w), torch.nan, device=DEV)
    t_[:, i] = x.T
    mat = torch.full((1, h * w), -2.0, device=DEV)
    mat[0, i] = v["mat"].float()
    u = lambda z: torch.nn.functional.unfold(z.view(len(z), 1, h, w), 3, padding=1)[:, :, i]
    k = u(t_)
    memes = u(mat + 3)[0] == (v["mat"].float() + 3)[None]
    k = torch.where(memes[None], k, torch.nan)
    return torch.nn.functional.normalize(torch.nan_to_num(torch.nanmedian(k, 1).values).T + 1e-6 * v["N"], dim=1)


@torch.no_grad()
def relever(o, v, leds, tours=3, spp=24, releve=None, relief=True, graine=11):
    """Albédo, normale et force du reflet de chaque pixel de la vue `v`, lus sur les lampes `leds`. Rend le dict que lit le traceur."""
    I, ok, N, n = v["I"], v["ok"].clone(), v["N"], len(v["pix"])
    masque = torch.zeros(o.L, dtype=torch.bool, device=DEV)
    masque[leds] = True
    ok &= masque
    touche = v["face"] >= 0
    metal = t(o.metal, torch.bool)[v["mat"].clamp_min(0)] & touche
    plancher = 0.01 * float(lum(I)[ok].mean())
    if releve is None:
        cos = (v["l"] * N[:, None]).sum(2)
        x = torch.where((ok & (cos > 0.25))[..., None], math.pi * I / (v["E"] * cos.clamp_min(0.05))[..., None], torch.nan)
        rho = torch.nan_to_num(torch.nanquantile(x, 0.35, 1), 0.05)
        rho = torch.where(metal[:, None], 0.05 * rho, rho).clamp(0.002, 0.95)
        releve = {"rho": rho, "n": N.clone(), "f0": torch.zeros(n, device=DEV)}
    releve = dict(releve)
    for tour in range(tours):
        rho, nn = releve["rho"], releve["n"]
        S0 = o.tracer(v["k"], v["pix"], spp, graine, {**releve, "rho": torch.zeros_like(rho)})
        S = o.tracer(v["k"], v["pix"], spp, graine, releve)
        G = ((S - S0) / rho[:, None].clamp_min(1e-4)).clamp_min(0)  # ce que la lampe donne à un mat blanc en ce point, rebonds compris
        # la force du reflet des métaux, lissée par pixel : taches, usure
        if metal.any():
            w = ok & (lum(S0) > 0.6 * lum(S))
            r = ((lum(I) - lum(S - S0)).clamp_min(0).clamp(max=4 * lum(S0) + plancher) * w).sum(1) / (lum(S0) * w).sum(1).clamp_min(1e-9)
            pas = torch.where(metal & (w.sum(1) >= 3), r.clamp(0.3, 3).log(), 0.0)
            releve["f0"] = (releve["f0"] + 0.7 * pas).clamp(-1.5, 0.8)
            S0 = S0 * torch.exp(0.7 * pas)[:, None, None]
        T_ = I - S0
        w = poids_mesures(I, S0, ok[..., None], plancher)
        for _ in range(2):  # moindres carrés repondérés : un reflet mal placé ne doit pas blanchir la couleur
            neuf = ((w * G * T_).sum(1) / (w * G * G).sum(1).clamp_min(1e-12))
            e = (T_ - neuf[:, None] * G).abs() * w.sqrt().clamp(max=1e9)
            w = w * (1 / e.clamp_min(1.0))
        vu = ok.sum(1) >= 3
        releve["rho"] = torch.where((vu & touche)[:, None], neuf.clamp(0.001, 0.95), rho)
        if relief and tour < tours - 1:
            g, c = lum(G), lum(T_) / lum(releve["rho"])[:, None].clamp_min(1e-3)
            a = (v["E"] * v["vu"] / math.pi * 0.95)[..., None] * v["l"]
            cos = (a * nn[:, None]).sum(2).clamp_min(0)
            indirect = (g - cos).clamp_min(0)
            p = lum(w) * lum(releve["rho"])[:, None] ** 2
            clair = p * (cos > 0.05 * cos.amax(1, keepdim=True))
            M = torch.einsum("nl,nli,nlj->nij", clair, a, a)
            b = torch.einsum("nl,nli->ni", clair * (c - indirect), a)
            force = M.diagonal(dim1=1, dim2=2).sum(1) / 3
            reflet = (lum(S0) * ok).sum(1) / (lum(S) * ok).sum(1).clamp_min(1e-9)  # là où le reflet domine, l'ombrage ne dit plus rien du relief
            la = force * torch.where(metal, 3.0, 0.02 + 2.0 * reflet**2) + 1e-12
            M = M + la[:, None, None] * torch.eye(3, device=DEV)
            x = torch.linalg.solve(M, (b + la[:, None] * N)[..., None])[..., 0]
            x = torch.nn.functional.normalize(x, dim=1)
            cosn = (x * N).sum(1, keepdim=True)
            lim = math.cos(math.radians(55))
            x = torch.where(cosn < lim, torch.nn.functional.normalize(x + (lim - cosn).clamp_min(0) * 1.5 * N, dim=1), x)
            # Une normale n'est gardée que si elle explique vraiment mieux les lampes vues que ses voisines, ou que la forme seule (E259 : sinon des pixels brillants partent de travers et sortent noirs sous une lampe)
            R_, S_, Y = lum(releve["rho"])[:, None], lum(S0), torch.log(lum(I).clamp_min(0) + plancher)
            droit = (a * N[:, None]).sum(2).clamp_min(0)  # ce que la forme seule reçoit de chaque lampe
            lit = ok & (lum(I) > 0.5 * lum(S0) + 0.3 * R_ * droit)
            def cout(z):
                c = (a * z[:, None]).sum(2).clamp_min(0)
                eteint = (lit & (c < 0.3 * droit)).sum(1)  # une lampe que la photo montre et que cette normale éteint
                return ((torch.log(R_ * (c + indirect) + S_ + plancher) - Y).abs().clamp(max=2) * ok).sum(1) / ok.sum(1).clamp_min(1) + 0.5 * eteint
            mieux, c0 = x, cout(x)
            for z, marge in ((voisine(v, x), 0.01), (N, 0.02)):
                if z is not None:
                    cz = cout(z)
                    m = cz < c0 + marge
                    mieux, c0 = torch.where(m[:, None], z, mieux), torch.where(m, cz, c0)
            releve["n"] = torch.where((vu & touche)[:, None], mieux, N)
        elif not relief:
            releve["n"] = N.clone()
    return releve


@torch.no_grad()
def regler_piece(o, vues, R, mats, faces, leds):
    """Albédo du support et lueur de la pièce, lus dans les ombres : là, rien ne vient droit de la lampe."""
    if o.desc["support"] is None:
        essais = [(0.0, l) for l in (0, 1e-4, 3e-4, 1e-3, 3e-3, 1e-2)]
    else:
        essais = [(a, l) for a in (0.002, 0.01, 0.03, 0.08, 0.2) for l in (0, 1e-4, 3e-4, 1e-3, 3e-3, 1e-2)]
    mieux = (np.inf, o.piece)
    for e in essais:
        o.piece, c, n = e, 0.0, 0
        o.poser(mats, faces)
        for v, r in zip(vues, R):
            m = v["sain"] & ~v["vu"]
            m[:, [j for j in range(o.L) if j not in set(leds)]] = False
            if int(m.sum()) < 200:
                continue
            p = 0.003 * float(lum(v["I"])[v["ok"]].mean())
            d = (torch.log(lum(o.tracer(v["k"], v["pix"], 32, 9, r)) + p) - torch.log(lum(v["I"]).clamp_min(0) + p)).abs().clamp(max=3)
            c, n = c + float(d[m].sum()), n + int(m.sum())
        if n and c / n < mieux[0]:
            mieux = (c / n, e)
    o.piece = mieux[1]
    o.poser(mats, faces)
    return mieux


QS = (0.05, 0.25, 0.5, 0.75, 0.9, 0.97, 0.99)


@torch.no_grad()
def regler(o, vues, leds, essais, graine=0, dire=print):
    """Reflet de chaque matière, recherche au hasard. Pour chaque essai la couleur de chaque pixel est remise à son mieux : seule la forme du reflet compte."""
    h = np.random.default_rng(graine)
    bas, haut = np.where(o.metal[:, None], BAS_M, BAS), np.where(o.metal[:, None], HAUT_M, HAUT)
    q = np.where(o.metal[:, None], [math.log(0.15), math.log(3), 0.3, math.log(0.6), 0, 0, 0.4, 0], [math.log(0.5), math.log(1.6), 0.3, math.log(0.04), 0.3, 0.0, 0.4, 0])
    teinte, couleurs = np.ones((o.K, 3)), np.full((o.K, 3), 0.3)
    for i in np.flatnonzero(o.metal):  # la teinte d'un métal : celle de sa lumière la plus forte
        c = torch.cat([v["I"][v["mat"] == i].reshape(-1, 3) for v in vues])
        if len(c):
            c = c[torch.argsort(lum(c))[int(0.9 * len(c)):]].sum(0).cpu().numpy()
            teinte[i] = c / c.max()
    masque = torch.zeros(o.L, dtype=torch.bool, device=DEV)
    masque[leds] = True
    o.poser(matieres(o, q, teinte), couleurs)
    R = [relever(o, v, leds, 2, 16) for v in vues]
    note, larg = np.full(o.K, np.inf), 0.35
    plancher = 0.01 * float(torch.cat([lum(v["I"])[v["ok"]] for v in vues]).mean())
    G = None
    for it in range(essais):
        if it in (essais // 3, 2 * essais // 3):  # le reflet a changé : la couleur et le relief aussi
            o.poser(matieres(o, q, teinte), couleurs)
            R = [relever(o, v, leds, 2, 16, r) for v, r in zip(vues, R)]
            for i in range(o.K):
                c = torch.cat([r["rho"][v["mat"] == i] for v, r in zip(vues, R)])
                if len(c):
                    couleurs[i] = c.mean(0).clamp(0.003, 0.95).cpu().numpy()
            dire("   pièce (écart dans l'ombre, (support, lueur))", regler_piece(o, vues, R, matieres(o, q, teinte), couleurs, leds))
            note[:], G = np.inf, None
        p = q if np.isinf(note).all() else np.clip(q + h.normal(size=q.shape) * (haut - bas) * larg * (h.random(q.shape) < 0.45), bas, haut)
        o.poser(matieres(o, p, teinte), couleurs)
        if G is None:
            G = []
            for v, r in zip(vues, R):
                S0 = o.tracer(v["k"], v["pix"], 32, 5, {**r, "rho": torch.zeros_like(r["rho"])})
                G.append(((o.tracer(v["k"], v["pix"], 32, 5, r) - S0) / r["rho"][:, None].clamp_min(1e-4)).clamp_min(0))
        c, n = np.zeros(o.K), np.full(o.K, 1e-9)
        for v, r, g in zip(vues, R, G):
            S0 = o.tracer(v["k"], v["pix"], 16, 3, {**r, "rho": torch.zeros_like(r["rho"])})
            ok = v["ok"] & masque
            w = poids_mesures(v["I"], S0, ok[..., None], plancher)
            rho = ((w * g * (v["I"] - S0)).sum(1) / (w * g * g).sum(1).clamp_min(1e-12)).clamp(0.001, 0.95)
            A, B = torch.log(lum(S0 + rho[:, None] * g) + plancher), torch.log(lum(v["I"]).clamp_min(0) + plancher)
            for i in range(o.K):
                j = v["mat"] == i
                if int(j.sum()) < 60:
                    continue
                a, b, k = A[j][:, leds], B[j][:, leds], ok[j][:, leds]
                point = ((a - b).abs().clamp(max=1.5) * k).sum() / k.sum().clamp_min(1)
                # la distribution de ce qui dépasse la couleur, lampe par lampe : un pic absent coûte, même si sa place est fausse d'un degré
                base = torch.log(lum(rho[j][:, None] * g[j][:, leds]) + plancher)
                da, db = torch.where(k, a - base, 0.0).sort(0).values, torch.where(k, b - base, 0.0).sort(0).values
                rang = (torch.tensor(QS, device=DEV) * (len(da) - 1)).long()
                forme = (da[rang] - db[rang]).abs().clamp(max=2).mean()
                c[i] += float(0.5 * point + forme) * int(j.sum())
                n[i] += int(j.sum())
        c = np.where(n > 1, c / n, 0.0)
        mieux = c < note
        q, note = np.where(mieux[:, None], p, q), np.where(mieux, c, note)
        if it % 25 == 24:
            larg = max(0.03, larg * 0.8)
    o.poser(matieres(o, q, teinte), couleurs)
    for i, m in enumerate(matieres(o, q, teinte)):
        dire(f"   {o.noms[i]:24s} coût {note[i]:.3f} r {m['r1']:.3f} et {m['r2']:.3f} poids {m['w2']:.2f} F0 {m['f0'].mean():.3f} sigma {m['sigma']:.2f} duvet {m['sheen']:.2f} couleur {np.round(couleurs[i], 3)}")
    return q, teinte, couleurs


def renvoyer(o, vues, R, couleurs, cote=2.0):
    """Couleur de chaque face pour la lumière que l'objet se renvoie : celle lue par petits cubes de `cote` mm, sinon celle de sa matière."""
    mo = o.scene.maillage_objet
    c = mo.v[mo.f].mean(1)
    bas = c.min(0).values
    code = lambda p, m: ((torch.floor((p - bas) / cote).long() * torch.tensor([100_003 * 1009, 1009, 1], device=DEV)).sum(1)) * 64 + m
    u, inv = code(c, o.scene.matiere.long()).unique(return_inverse=True)
    s, n = torch.zeros(len(u), 3, device=DEV), torch.zeros(len(u), device=DEV)
    for v, r in zip(vues, R):
        ok = v["mat"] >= 0
        k = code(v["P"][ok], v["mat"][ok])
        i = torch.searchsorted(u, k).clamp(max=len(u) - 1)
        bon = u[i] == k
        s.index_add_(0, i[bon], r["rho"][ok][bon]), n.index_add_(0, i[bon], torch.ones(int(bon.sum()), device=DEV))
    defaut = t(couleurs)[o.scene.matiere.long()]
    return torch.where((n[inv] > 2)[:, None], s[inv] / n[inv].clamp_min(1)[:, None], defaut).clamp(0.002, 0.95)


def unir(o, v, r, n=3):
    """Une couleur par matière, ou jusqu'à trois quand elle en a plusieurs franches (doublure noire et jaune) : chaque pixel prend la plus proche."""
    rho, f0 = r["rho"].clone(), r["f0"].clone()
    h, w = v["cadre"][1] - v["cadre"][0], v["cadre"][3] - v["cadre"][2]
    place = (v["pix"][:, 1].long() - v["cadre"][0]) * w + v["pix"][:, 0].long() - v["cadre"][2]
    for i in range(o.K):
        j = torch.nonzero(v["mat"] == i)[:, 0]
        if len(j) < 50:
            continue
        f0[j] = r["f0"][j].mean()
        # couleur lissée sur 7 pixels dans la matière : chaque grain de la photo choisirait sinon sa propre teinte
        z = torch.zeros(4, h * w, device=DEV)
        z[:3, place[j]], z[3, place[j]] = r["rho"][j].clamp_min(1e-3).log().T, 1
        z = torch.nn.functional.avg_pool2d(z.view(1, 4, h, w), 7, 1, 3)[0].reshape(4, -1)[:, place[j]]
        x = (z[:3] / z[3].clamp_min(1e-6)).T
        c = x[torch.randperm(len(x), device=DEV, generator=torch.Generator(DEV).manual_seed(0))[:20_000]]
        m = c.median(0).values[None]
        while len(m) < n:
            d = torch.cdist(c, m).min(1).values
            if float((d > 0.8).float().mean()) < 0.05:
                break
            m = torch.cat([m, c[d > 0.8].median(0).values[None]])
            for _ in range(8):
                a = torch.cdist(c, m).argmin(1)
                m = torch.stack([c[a == z].median(0).values if (a == z).sum() > 20 else m[z] for z in range(len(m))])
        rho[j] = m.exp()[torch.cdist(x, m).argmin(1)]
    return rho, f0


def melanger(o, v, uni, vraie, genre):
    """Une partie seulement des variations de couleur de la photo. `clarte` ou `teinte` : l'une des deux, l'autre unie. `lisse` ou `fin` : au-dessus ou au-dessous de 3 mm."""
    a, b = uni.clamp_min(1e-3).log(), vraie.clamp_min(1e-3).log()
    d = b - a
    if genre in ("clarte", "teinte"):
        c = d.mean(1, keepdim=True)
        return (a + (c if genre == "clarte" else d - c)).exp().clamp(0.001, 0.95)
    h, w = v["cadre"][1] - v["cadre"][0], v["cadre"][3] - v["cadre"][2]
    place = (v["pix"][:, 1].long() - v["cadre"][0]) * w + v["pix"][:, 0].long() - v["cadre"][2]
    mm = float((v["P"] - t(o.camera(v["k"])[1])).norm(dim=1).median()) / o.camera(v["k"])[2][0]
    k = max(3, round(3 / mm) // 2 * 2 + 1)
    s = torch.zeros_like(d)
    for i in range(o.K):
        j = torch.nonzero(v["mat"] == i)[:, 0]
        if len(j):
            z = torch.zeros(4, h * w, device=DEV)
            z[:3, place[j]], z[3, place[j]] = d[j].T, 1
            z = torch.nn.functional.avg_pool2d(z.view(1, 4, h, w), k, 1, k // 2)[0].reshape(4, -1)[:, place[j]]
            s[j] = (z[:3] / z[3].clamp_min(1e-6)).T
    return (a + (s if genre == "lisse" else d - s)).exp().clamp(0.001, 0.95)


def d_usine(o, pas, graine, mesuree=False, voisine=False):
    """Une matière de nos lois pour chaque matière de l'objet, de la même sorte, deux à deux distinctes comme l'usine l'exige. Rend (fiches pour `Objet.poser`, tuiles)."""
    import random

    from labo.sim2 import matieres as M

    alea, L = random.Random(f"jumeau {graine}"), []
    for i in range(o.K):
        sorte = next((s for m, s in SORTES if m in o.noms[i].lower()), "plastique_satine")
        sorte, _, metal = sorte.partition(":")
        for essai in range(200):
            m = M.substance(alea, sorte, pas, metal or None)
            if essai > 150 or all(M.distinctes(m, x, pas) for x in L):
                break
        L.append(m)
    F = [{"metal": bool(m["metal"]), "r1": m["r"], "r2": min(1.0, m["r"] * m["ratio2"]), "w2": m["w2"], "f0": np.array(m["f0"]), "sigma": min(1.0, m["sigma"]), "sheen": m["sheen"], "sheen_r": m["sheen_r"], "vernis": m["vernis"],
          "vernis_r": m["vernis_r"], "sss_mm": m["sss_mm"], "sorte": m["nom"], "classe": m["sorte"]} for m in L]
    if mesuree or voisine:
        from labo.sim2 import traceur as T
        from labo.sim2.contenu import rapprocher
        from labo.sim2.mesuree_loi import caler

        d = {"mats": [{"metal": m["metal"], "substance": m["sur"], "sorte": m["sorte"], "nom": m["nom"], "r_ref": m["r"], **({"tuileA": m["A"], "coteA": M.Fiches.lire(tuple(m["A"]), "cote")} if m["A"] else {})} for m in L]}
        if voisine:  # une « scène » d'une face par matière : mêmes règles que pour l'usine
            d, g = rapprocher(d, {"e": np.arange(o.K), "r1": np.repeat([m["r"] for m in L], 3), "r2": np.repeat([min(1.0, m["r"] * m["ratio2"]) for m in L], 3)}, graine)
            for i, (f, m, c) in enumerate(zip(F, L, d["mats"])):
                f["r1"], f["r2"], m["A"] = float(g["r1"][3 * i]), float(g["r2"][3 * i]), c.get("tuileA") or m["A"]
                f.update({k: c[k] for k in (*T.VARIE, "coteA") if k in c})
        for f, c in zip(F, caler(d, graine)["mats"]):
            f.update({k: c[k] for k in ("rebond", "ampA") if k in c})
            if x := c.get("reflet_mesure"):
                f.update({"r1": x["r"], "r2": min(1.0, x["r"] * x["ratio2"]), "w2": x["w2"], "f0": np.full(3, x["f0"]), "sigma": x["sigma"], "sheen": x["sheen"], "sheen_r": x["sheen_r"]})
    return F, [m["A"] for m in L]


def poser_mesurees(o, F, graine, uv):
    """Remplace par de vraies matières mesurées ce que nos lois mesurent (`v4+vrais`). Rend la fonction qui corrige la lumière tracée, pixel par pixel."""
    import random

    from labo.sim2 import mesurees as B

    alea, table = random.Random(f"jumeau btf {graine}"), B.fiches(B.dossier())
    dispo, mats = B.disponibles(table, False), []
    familles = {"tissu": "tissu", "satin": "tissu", "tissu_duveteux": "tissu", "daim": "tissu", "cuir_lisse": "cuir", "cuir_graine": "cuir", "pierre_brute": "pierre", "pierre_polie": "pierre", "bois_brut": "bois", "bois_verni": "bois", "papier": "papier"}
    veut = {}
    for i, f in enumerate(F):
        if f.get("classe") in familles and familles[f["classe"]] in dispo:
            veut.setdefault(familles[f["classe"]], []).append(i)
    nom = {}
    for fam, L in veut.items():
        for i, x in zip(L, B.sans_jumeaux(alea, dispo[fam], len(L), table)):
            nom[i] = x
    for i, f in enumerate(F):
        if i in nom:
            f["lambert"] = 1.0
            mats.append({"mesuree": nom[i], "gain": (1 / np.maximum(np.array(table[nom[i]]["albedo"]), 1e-3)).tolist(), "rho0": [1.0] * 3})
        else:
            mats.append({})

    def corriger(k, pix, graine_):
        R, C, foc, cen, Lp, La = o.camera(k)
        garde, o.scene.desc = o.scene.desc, {**o.scene.desc, "mats": mats}
        r = B.facteur(o.scene, t(R)[None], t(C)[None], foc[0], cen, t(Lp)[None], pix, torch.zeros(len(pix), dtype=torch.long, device=DEV), flou=FLOU, graine=graine_)
        o.scene.desc = garde
        return r

    return corriger, [[o.noms[i], n] for i, n in nom.items()]


def capteur(o, rad, k, graine, bruit=BRUIT):
    """De la radiance à la valeur rangée dans une photo, noir retiré."""
    I = rad * o.ech
    if o.jeu == "martine":
        g = torch.Generator(DEV).manual_seed(graine)
        I = I + (t(bruit[0]) + t(bruit[1]) * I.clamp_min(0)).sqrt() * torch.randn(I.shape, generator=g, device=DEV)
        I = I.clamp(max=1.0)
    elif getattr(o.s, "coupe", False) or getattr(o.s, "plafond", None) is not None:  # photos 8 bits d'OpenIllumination
        p = t(o.s.plafond)[None]
        I = torch.round((I / p).clamp(0, 1) * 255) / 255 * p
    return I


def erreur(o, v, r, leds, spp=48):
    """Erreur médiane en logarithme par matière, sur les lampes `leds`."""
    S = o.tracer(v["k"], v["pix"], spp, 77, r)
    plancher = 0.01 * float(lum(v["I"])[v["ok"]].mean())
    d = torch.log((lum(S) + plancher) / (lum(v["I"]).clamp_min(0) + plancher)).abs()
    s = {}
    for i in [None, *range(o.K)]:
        m = v["ok"].clone()
        m[:, [j for j in range(o.L) if j not in set(leds)]] = False
        if i is not None:
            m &= (v["mat"] == i)[:, None]
        if int(m.sum()) > 300:
            s["tout" if i is None else o.noms[i]] = round(float(d[m].median()), 4)
    return s


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("jeu"), p.add_argument("objet"), p.add_argument("tier"), p.add_argument("sortie", type=Path)
    p.add_argument("--refs", type=lambda x: [int(y) for y in x.split(",")], required=True)
    p.add_argument("--vues", type=int, default=8)
    p.add_argument("--versions", default="A,B,C")
    p.add_argument("--pas", type=float)
    p.add_argument("--reglage", type=int, default=4, help="nombre de poses qui règlent le reflet")
    p.add_argument("--essais", type=int, default=240)
    p.add_argument("--spp", type=int, default=64)
    p.add_argument("--pixels", type=int, default=14_000)
    a = p.parse_args()
    t0 = time.time()
    o = Objet(a.jeu, a.objet, a.tier, a.pas)
    print(a.objet, len(o.geo["f"]), "faces,", o.K, "matières", o.noms, "métal", o.metal.tolist(), f"{time.time() - t0:.0f} s", flush=True)
    toutes = list(o.s.poses)
    poses = sorted({k for r in a.refs for k in (choisir_vues(o.s, r, a.vues) if a.vues > 1 else [r])})
    o.s.poses = toutes
    # 1. Le reflet
    regl = choisir_vues(o.s, a.refs[0], max(a.reglage, 2))[: a.reglage]
    juge = [k for k in a.refs if k not in regl][:3]
    pairs, impairs = list(range(0, o.L, 2)), list(range(1, o.L, 2))
    V = [o.vue(k, a.pixels) for k in regl]
    q, teinte, couleurs = regler(o, V, pairs, a.essais)
    mats = matieres(o, q, teinte)
    R = [relever(o, v, pairs) for v in V]
    faces = renvoyer(o, V, R, couleurs)
    print(f"réglé, {time.time() - t0:.0f} s", flush=True)
    # 2. Le jugement, sur des poses et des lampes qui n'ont rien réglé
    bilan = {"objet": a.objet, "piece": o.piece, "noms": o.noms, "numeros": o.numeros.tolist(), "q": q.tolist(), "teinte": teinte.tolist(), "couleurs": couleurs.tolist(), "regl": regl, "juge": {}}
    o.poser(mats, faces)
    for k in juge:
        v = o.vue(k, 3 * a.pixels)
        for nom, relief in (("A", True), ("B", False)):
            bilan["juge"][f"{nom}{k}"] = e = erreur(o, v, relever(o, v, pairs, relief=relief), impairs)
            print("  pose", k, nom, "lampes de jugement :", e, flush=True)
    d = {n: a.sortie / n / a.objet for n in a.versions.split(",")}
    usine, correction = {}, {}
    for n in d:  # « D2 » : la version D, second tirage
        couleur, relief, reflet = VERSIONS[n[0]]
        F, tuiles = d_usine(o, float(torch.median((V[0]["P"] - t(o.camera(regl[0])[1])).norm(dim=1))) / o.camera(regl[0])[2][0], int(n[1:] or 0), "mesuree" in (relief, reflet), "voisine" in (relief, reflet)) if {relief, reflet} & {"usine", "mesuree", "voisine", "btf"} else (None, None)
        if reflet == "unique":  # témoin : le même reflet partout. Si la copie garde les confusions, la couleur et le relief lus les expliquent à eux seuls
            j = int(np.argmax([(V[0]["mat"] == i).sum().item() for i in range(o.K)]))
            ici = [mats[j]] * o.K
        elif reflet == "regle" and relief == "mesuree":  # le reflet réglé, mais le relief et son effacement par la loi mesurée
            ici = [{**m, **{k: f[k] for k in ("ampA", "rebond") if k in f}} for m, f in zip(mats, F)]
        else:
            ici = F if reflet in ("usine", "mesuree", "voisine", "btf") else mats
        usine[n] = (ici, tuiles if relief in ("usine", "mesuree", "voisine", "btf") else None)
        if reflet == "btf":
            correction[n], bilan[f"mesurees_{n}"] = poser_mesurees(o, F, int(n[1:] or 0), None)
            usine[n] = (F, [None if f.get("lambert") else x for f, x in zip(F, tuiles)])
        if tuiles:
            bilan[f"usine_{n}"] = [[o.noms[i], F[i]["sorte"], tuiles[i], round(float(F[i]["r1"]), 3)] for i in range(o.K)]
    uv = o.coordonnees()
    for x in d.values():
        x.mkdir(parents=True, exist_ok=True)
        (x / "bilan.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=1))
    # 3. Les photos refaites
    for k in poses:
        reste = [n for n in d if not (d[n] / f"pose_{k:02d}.npz").exists()]
        if not reste:
            continue
        v = o.vue(k)
        o.poser(mats, faces)
        tout = list(range(o.L))
        base = relever(o, v, tout)
        uni, uni_f0 = unir(o, v, base)
        plate = relever(o, v, tout, relief=False) if any(VERSIONS[n[0]][1] == "maille" for n in reste) else None
        for n in reste:
            couleur, relief, reflet = VERSIONS[n[0]]
            r = dict(plate if relief == "maille" else base)
            if couleur == "uni":
                r["rho"], r["f0"] = uni, uni_f0
            elif couleur != "photo":
                r["rho"], r["f0"] = melanger(o, v, uni, base["rho"], couleur), uni_f0 if couleur == "teinte" else base["f0"]
            if relief in ("usine", "mesuree", "voisine", "btf"):
                r["n"], r["motif"] = torch.zeros_like(base["n"]), True
            if reflet in ("usine", "mesuree", "voisine", "btf"):
                r["f0"] = torch.zeros_like(base["f0"])
            o.poser(usine[n][0], faces, usine[n][1], uv)
            I = []
            for z in range(0, len(v["pix"]), 400_000):
                px = v["pix"][z:z + 400_000]
                rad = o.tracer(k, px, a.spp, 1000 + k, {x: y[z:z + 400_000] if torch.is_tensor(y) else y for x, y in r.items()}, flou=FLOU, mat=v["mat"][z:z + 400_000])
                I.append(capteur(o, rad * correction[n](k, px, k) if n in correction else rad, k, 7 * k + z))
            I = torch.cat(I)
            c = v["cadre"]
            toile = torch.zeros(o.L, c[1] - c[0], c[3] - c[2], 3, device=DEV, dtype=torch.float16)
            toile[:, torch.as_tensor(v["y"] - c[0], device=DEV), torch.as_tensor(v["x"] - c[2], device=DEV)] = I.transpose(0, 1).half()
            ecrire(d[n], k, c, toile.cpu().numpy())
        print("pose", k, reste, f"{time.time() - t0:.0f} s", flush=True)
    print("FIN", a.objet, f"{time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    principal()
