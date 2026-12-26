"""Le moteur face à de vraies photos : on règle quelques nombres par zone sur une moitié des poses et des LED, on juge sur l'autre.

python -m labo.sim2.reel <objet> <sortie> [--essais 220]      objet : lambertian, specular, rock, moka_pot
La géométrie, les caméras et les LED viennent de MARTINE. On ne règle que la réflectance : rugosité, second lobe, niveau du reflet, part diffuse, albédo du support. La couleur diffuse de
chaque point (`rock`) est lue sur les mesures de réglage seules. Le même réglage sert ensuite à l'ancien simulateur.
"""

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.lecture import charger_scene, charger_sphere, racine
from labo.sim2 import traceur as T

POSES = {"rock": ((0, 24, 40), (12, 52, 70)), "moka_pot": ((0, 20, 40, 66), (10, 30, 50, 60)), "lambertian": ((0, 6, 12), (3, 9, 15)), "specular": ((0, 6, 12), (3, 9, 15))}
GAIN = 1.15  # la calibration des LED suppose une sphère mate d'albédo 1. Une vraie peinture blanche renvoie moins : les LED sont donc un peu plus fortes


def repere(haut):
    """Rotation qui amène la verticale du support sur z."""
    z = haut / np.linalg.norm(haut)
    x = np.cross([0, 1.0, 0] if abs(z[1]) < 0.9 else [1.0, 0, 0], z)
    x /= np.linalg.norm(x)
    return np.stack([x, np.cross(z, x), z])


def charger(objet):
    """Scène lue, maillage et caméras dans un repère droit centré sur l'objet, zone par face et nom des zones."""
    if objet in ("lambertian", "specular"):
        s = charger_sphere(objet)
        Q = np.eye(3)
    else:
        s = charger_scene("martine", objet, "d8")
        Q = repere(s.haut)
    v, f = s.rayons.sommets, s.rayons.faces
    c = v.mean(0, dtype=np.float64)
    v = ((v - c) @ Q.T).astype(np.float32)
    zone, noms, metaux = np.zeros(len(f), np.int64), [objet], {}
    if objet == "moka_pot":
        d = racine() / "martine/moka_pot/verite"
        z = np.load(d / "zone_faces.npy")
        m = json.loads((d / "materiaux.json").read_text(encoding="utf-8"))
        fiches = {int(q["id"]): q for q in m["zones"]}
        ids, zone = np.unique(z, return_inverse=True)
        noms = [fiches[i]["nom"] if i in fiches else f"zone_{i}" for i in ids]
        metaux = {n: fiches[i]["matiere"] in ("aluminium", "laiton", "acier") if i in fiches else True for n, i in zip(noms, ids)}
    return s, v, f, np.einsum("ij,vjk->vik", Q, s.R), (s.C - c) @ Q.T, zone, noms, metaux, Q, c


def normales_sommets(v, f, tours=0):
    """`tours` : lissages le long des arêtes. Le bruit du scan (0,05 mm) fait scintiller un métal poli qui ne scintille pas."""
    v, f = torch.as_tensor(v, device="cuda"), torch.as_tensor(f, device="cuda").long()
    n = torch.zeros_like(v)
    for i in range(0, len(f), 4_000_000):
        g = f[i:i + 4_000_000]
        c = torch.linalg.cross(v[g[:, 1]] - v[g[:, 0]], v[g[:, 2]] - v[g[:, 0]])
        for j in range(3):
            n.index_add_(0, g[:, j], c)
    n = n / n.norm(dim=1, keepdim=True).clamp_min(1e-20)
    for _ in range(tours):
        s = n.clone()
        for a, b in ((0, 1), (1, 2), (2, 0)):
            for i in range(0, len(f), 8_000_000):
                g = f[i:i + 8_000_000]
                w = ((n[g[:, a]] * n[g[:, b]]).sum(1, keepdim=True) > 0.9).float()  # une arête vive reste vive
                s.index_add_(0, g[:, a], w * n[g[:, b]])
                s.index_add_(0, g[:, b], w * n[g[:, a]])
        n = s / s.norm(dim=1, keepdim=True).clamp_min(1e-20)
    return n.cpu().numpy()


class Reel:
    """Mesures réelles en des pixels tirés au hasard, et de quoi les simuler."""

    def __init__(self, objet, par_pose=2600):
        self.objet = objet
        self.s, v, f, self.R, self.C, zone, self.noms, self.metaux, self.Q, self.centre = charger(objet)
        s = self.s
        self.K = len(self.noms)
        self.metal = np.array([bool(self.metaux.get(n, False)) for n in self.noms])
        n = normales_sommets(v, f, 12 if objet == "moka_pot" else 0)
        nf = len(f)
        self.geo = {"v": v, "f": f, "n": n, "e": zone.astype(np.uint8), "rho": np.broadcast_to(np.float16(0.4), (3 * nf, 3)), "f0": np.broadcast_to(np.float16(0.04), (3 * nf, 3)),
                    "r1": np.broadcast_to(np.float16(1), (3 * nf,)), "r2": np.broadcast_to(np.float16(1), (3 * nf,)), "m": np.broadcast_to(np.float16(0), (3 * nf,)),
                    "uv": np.broadcast_to(np.float16(0), (3 * nf, 2))}
        self.desc = {"mats": [self.fiche(p) for p in [[0.4, 0.04, 0.5, 0, 1.6, 0.4, 0]] * self.K], "support": None, "cible": [0, 0, 0], "n": 0}
        self.bas = float(v[:, 2].min())
        self.leds = s.leds
        h = np.random.default_rng(0)
        self.pix, self.vue, self.I, self.ok, self.test = [], [], [], [], []
        ech = np.asarray(echelle_rvb(), np.float32)
        for j, poses in enumerate(POSES[objet]):
            for k in poses:
                y, x = np.nonzero(s.masque(k))
                i = h.choice(len(y), min(par_pose, len(y)), replace=False)
                y0, y1, x0, x1 = y.min(), y.max() + 1, x.min(), x.max() + 1
                im, brut = s.pile(k, (y0, y1, x0, x1))
                self.I.append(im[:, y[i] - y0, x[i] - x0].transpose(1, 0, 2) / ech)
                self.ok.append((brut[:, y[i] - y0, x[i] - x0].T < 0.9) & ~s.exclues[k][None])
                self.pix.append(np.stack([x[i], y[i]], 1)), self.vue.append(np.full(len(i), k)), self.test.append(np.full(len(i), j == 1))
        cat = lambda l, d=torch.float32: torch.as_tensor(np.concatenate(l), dtype=d, device="cuda")
        self.pix, self.vue, self.I, self.ok, self.test = cat(self.pix), cat(self.vue, torch.long), cat(self.I), cat(self.ok, torch.bool), cat(self.test, torch.bool)
        self.Lp = np.einsum("vij,lj->vli", self.R, s.leds["pos"]) + self.C[:, None]
        self.La = np.einsum("vij,lj->vli", self.R, s.leds["axe"])
        self.scene = None
        # Zone et point vus par chaque pixel
        self.construire()
        d = torch.cat([(self.pix - torch.tensor([s.cx, s.cy], device="cuda")) / s.f, torch.ones(len(self.pix), 1, device="cuda")], 1)
        Rk = torch.as_tensor(self.R, dtype=torch.float32, device="cuda")[self.vue]
        d = torch.einsum("nij,nj->ni", Rk, d)
        d = d / d.norm(dim=1, keepdim=True)
        self.face, t = self.scene.maillage_objet.premier(torch.as_tensor(self.C, dtype=torch.float32, device="cuda")[self.vue], d)
        self.zone = torch.where(self.face >= 0, self.scene.etiquettes[self.face.clamp_min(0)], -1)
        L = self.I.shape[1]
        self.led_test = torch.arange(L, device="cuda") % 2 == 1

    @staticmethod
    def fiche(p, metal=False):
        """p : albédo, F0, rugosité, second lobe, rapport des rugosités, rugosité du diffus, part diffuse du métal."""
        rho, f0, r, w2, q, sigma, fond = p
        return {"metal": float(metal), "w2": float(w2), "sigma": float(sigma), "sheen": 0.0, "vernis": 0.0, "aniso": 0.0, "fond": float(fond), "creux": 0.0, "p": [float(x) for x in p]}

    def construire(self, support=None):
        self.desc["support"] = {"z": self.bas - 0.02, "rayon": 260.0, "albedo": support} if support else None
        self.scene = T.Scene(self.desc, self.geo)
        self.support = support

    def simuler(self, mats, spp=48, pix=None, vue=None, graine=0, **options):
        """Une scène dont toute la réflectance vient de la table des matières : on ne refait ni maillage ni tampon de coins."""
        t = torch.zeros(len(mats) + 1, T.N_MAT, device="cuda")
        for i, m in enumerate(mats):
            for k in ("metal", "w2", "sigma", "sheen", "vernis"):
                t[i, T.SUR[k]] = float(m[k])
            t[i, T.SUR["sheen_r"]], t[i, T.SUR["vernis_r"]], t[i, T.SUR["fond"]] = 0.4, 0.06, float(m["metal"] and m["fond"] > 0)
        t[len(mats), T.SUR["lambert"]] = 1
        self.scene.table = T.tampon(t)
        sc = self.scene
        s = self.s
        return T.tracer(sc, self.R, self.C, s.f, (s.cx, s.cy), self.Lp, self.La, s.leds["mu"], s.leds["I0"] * GAIN, self.pix if pix is None else pix, self.vue if vue is None else vue, spp=spp, graine=graine, **options)[0]

    def poser(self, q, couleur):
        """Écrit la réflectance de chaque zone aux coins des faces. `q` : [K, 7] log albédo, log F0, log rugosité, second lobe, log rapport, rugosité du diffus, part diffuse."""
        P = np.zeros((self.K, 8), np.float32)
        a, f0, r = np.exp(q[:, 0]), np.exp(q[:, 1]), np.exp(q[:, 2])
        P[:, 0:3] = np.clip(a[:, None] * couleur, 0.003, 0.97)
        P[self.metal, 0:3] = np.clip((f0[:, None] * couleur * q[:, 6:7])[self.metal], 0, 0.97)
        P[:, 3] = r
        P[:, 4:7] = np.where(self.metal[:, None], np.clip(f0[:, None] * couleur, 0.02, 0.98), f0[:, None])
        P[:, 7] = np.clip(r * np.exp(q[:, 4]), 0.03, 1)
        e = self.scene.etiquettes
        x = self.scene.coins_t[: len(e)]
        x[:, :, :8] = torch.as_tensor(P, device="cuda")[e][:, None]
        self.scene.coins = T.tampon(self.scene.coins_t)
        return [self.fiche([a[k], f0[k], r[k], q[k, 3], math.exp(q[k, 4]), q[k, 5], q[k, 6]], self.metal[k]) for k in range(self.K)]

    def simuler_param(self, q, couleur, spp, graine=0, **k):
        return self.simuler(self.poser(q, couleur), spp, graine=graine, **k)


def cout(sim, vrai, ok, eps):
    """Écart moyen en logarithme, borné, sur la moyenne des trois couleurs."""
    a, b = sim.mean(-1), vrai.mean(-1)
    d = (torch.log((a + eps) / (b.clamp_min(0) + eps))).abs().clamp(max=1.5) * ok
    return d


def regler(x, essais, graine=0, prof=7):
    """Recherche au hasard autour du meilleur point, zone par zone en parallèle : un seul rendu essaie une valeur pour chaque zone. Ne lit que les poses et les LED de réglage."""
    h = np.random.default_rng(graine)
    K, metal = x.K, x.metal
    train = ~x.test[:, None] & ~x.led_test[None] & x.ok & (x.zone >= 0)[:, None]
    eps = 0.03 * float(x.I.mean(-1)[train].mean())
    bas = np.array([np.log(0.005), np.log(0.004), np.log(0.03), 0.0, np.log(1.2), 0.0, 0.0])
    haut = np.array([np.log(0.95), np.log(0.98), np.log(1.0), 0.8, np.log(4.0), 1.0, 0.6])
    best = np.tile((bas + haut) / 2, (K, 1))
    best[:, 1], best[:, 6] = np.where(metal, np.log(0.6), np.log(0.04)), np.where(metal, 0.05, 0.0)
    note, larg, couleur = np.full(K, np.inf), 0.5, np.ones((K, 3))
    masses = [((x.zone == k)[:, None] & train) for k in range(K)]
    T_prof = dict(prof=prof)
    for tour in range(3):
        note[:] = np.inf
        for i in range(essais // 3):
            q = best.copy() if i == 0 else np.clip(best + h.normal(size=best.shape) * (haut - bas) * larg * (h.random(best.shape) < 0.45), bas, haut)
            q[~metal, 6] = 0
            q[~metal, 1] = np.clip(q[~metal, 1], np.log(0.004), np.log(0.09))
            y = x.simuler_param(q, couleur, (24, 48, 96)[tour], graine=1, **T_prof)
            d = cout(y, x.I, train, eps)
            for k in range(K):
                n = float(d[masses[k]].mean()) if masses[k].any() else 0.0
                if n < note[k]:
                    note[k], best[k] = n, q[k]
            if i % 10 == 9:
                larg = max(0.02, larg * 0.8)
        larg = (0.2, 0.08, 0.05)[tour]
        y = x.simuler_param(best, couleur, 96, **T_prof)
        for k in range(K):  # couleur de chaque zone : rapport des sommes, sur le réglage seul
            if masses[k].any():
                a, b = x.I[masses[k]].clamp_min(0).sum(0), y[masses[k]].sum(0)
                r = ((a / a.mean()) / (b / b.mean()).clamp_min(1e-6)).cpu().numpy()
                couleur[k] = couleur[k] * r / (couleur[k] * r).mean()
        print("tour", tour, "coût par zone", note.round(3), flush=True)
    return best, couleur, eps


def tourner(lot, Q, c):
    """Le lot dans le repère droit de l'objet."""
    from dataclasses import replace

    Q, c = torch.as_tensor(Q, dtype=torch.float32, device=lot.P.device), torch.as_tensor(c, dtype=torch.float32, device=lot.P.device)
    vu = lot.Ng.abs().sum(-1, keepdim=True) > 0
    return replace(lot, P=torch.where(vu, (lot.P - c) @ Q.T, 0.0), Ng=lot.Ng @ Q.T, C=(lot.C - c) @ Q.T, Lp=(lot.Lp - c) @ Q.T, La=lot.La @ Q.T, axes=Q @ lot.axes)


def lots(x, pose, q, couleur, albedo=None, spp=128):
    """À une pose de jugement : les vraies mesures, le nouveau moteur et l'ancien, aux mêmes pixels et cellules. `albedo` : [K, 3] ou rien."""
    from dataclasses import replace

    from affinite_contexte.descripteurs import depuis_cache
    from affinite_contexte.extraction import extraire
    from labo.sim2.ancien import rejouer_de

    s = x.s
    c = extraire(s, pose, 8)
    vrai = tourner(depuis_cache(c, None, "cuda"), x.Q, x.centre)
    mats = x.poser(q, couleur)
    vues = [int(k) for k in c["vues"]]
    y0, x0 = c["origine"]
    pix = torch.as_tensor(np.stack([c["px"][:, 1] + x0, c["px"][:, 0] + y0], 1).astype(np.float32), device="cuda")
    Y = x.simuler(mats, spp, pix=pix, vue=torch.full((len(pix),), pose, device="cuda"))
    vu = vrai.Ya.abs().sum((2, 3)) > 0
    i, v = torch.nonzero(vu, as_tuple=True)
    vt = torch.as_tensor(vues, device="cuda")
    p = torch.einsum("nj,njk->nk", vrai.P[vrai.rep[i]] - vrai.C[v + 1], torch.as_tensor(x.R, dtype=torch.float32, device="cuda")[vt[v + 1]])
    uv = s.f * p[:, :2] / p[:, 2:] + torch.tensor([s.cx, s.cy], device="cuda")
    Ya = torch.zeros_like(vrai.Ya)
    Ya[i, v] = x.simuler(mats, spp, pix=uv, vue=vt[v + 1], graine=1, bilineaire=True, bloc=vrai.q)
    neuf = replace(vrai, Y=Y, Ya=Ya)
    d = {"focale": s.f, "centre": (s.cx, s.cy), "support": x.desc["support"], "taille": float(np.abs(x.geo["v"]).max()) / 1.25}
    coins = x.scene.coins_t[: len(x.geo["f"]), 0].cpu().numpy()  # une valeur par face
    geo = {"v": x.geo["v"], "f": x.geo["f"], "n": x.geo["n"], "e": x.geo["e"], "rho": coins[:, 0:3], "r1": coins[:, 3:4], "f0": coins[:, 4:7], "r2": coins[:, 7:8]}
    loi = [{"metal": bool(m["metal"]), "w2": m["w2"], "sigma": m["sigma"], "sheen": 0.0, "vernis": 0.0, "aniso": 0.0, "enveloppe": 0.0, "fond": m["fond"], "relief": None, "grain": 0.0, "alpha": m["p"][2] ** 2,
            "alpha2": (m["p"][2] * m["p"][4]) ** 2, "f0": [m["p"][1]] * 3, "usure": 0.0, "finition": 0.0} for m in mats]
    ancien = rejouer_de(d, geo, {"mats": loi, "reliefs": [None] * len(loi), "direction": torch.tensor([0.0, 0, 1])}, c, replace(vrai, I0=vrai.I0 * GAIN), "cuda")
    return c, vrai, neuf, replace(ancien, I0=vrai.I0)


def couleur_par_cellule(vrai, sim, led_reglage):
    """Rapport par cellule et par couleur entre photo et simulation, lu sur les seules LED de réglage : la couleur propre de chaque point."""
    n = len(vrai.grille)
    ok = (vrai.ok & led_reglage[None])[..., None]
    a = torch.zeros(n, 3, device="cuda").index_add_(0, vrai.cellule, (vrai.Y * ok).sum(1))
    b = torch.zeros(n, 3, device="cuda").index_add_(0, vrai.cellule, (sim.Y * ok).sum(1))
    return (a / b.clamp_min(1e-7)).clamp(0.1, 10)


def erreurs(vrai, sim, led_test, zone, K, eps, teinte=None):
    """Erreur relative médiane et moyenne en logarithme sur les LED de jugement, par zone. `teinte` : [Nc, 3] facteur de couleur."""
    Y = sim.Y if teinte is None else sim.Y * teinte[vrai.cellule][:, None]
    ok = vrai.ok & led_test[None]
    d = (torch.log((Y.mean(-1) + eps) / (vrai.Y.mean(-1).clamp_min(0) + eps))).abs()
    r = []
    for k in [None, *range(K)]:
        m = ok if k is None else ok & (zone == k)[:, None]
        r.append((round(float(d[m].median()), 3), round(float(d[m].clamp(max=2).mean()), 3), int(m.sum())) if m.sum() > 500 else None)
    return r


if __name__ == "__main__":
    from dataclasses import replace

    from affinite_contexte.descripteurs import descripteurs

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("objet")
    p.add_argument("sortie", type=Path)
    p.add_argument("--essais", type=int, default=240)
    p.add_argument("--echelle", type=Path, default=Path.home() / "s/cmp/echelle.json")
    a = p.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    t = time.time()
    x = Reel(a.objet)
    print("chargé en", round(time.time() - t), "s,", x.K, "zones,", len(x.pix), "pixels", flush=True)
    bilans = {}
    for nom, prof in (("complet", 7), ("direct", 1)):
        t = time.time()
        meilleurs = None
        for support in (None, 0.03, 0.12) if x.objet in ("rock", "moka_pot") else (None,):
            x.construire(support)
            q, coul, eps = regler(x, a.essais if support is None or prof > 1 else a.essais // 2, prof=prof)
            y = x.simuler_param(q, coul, 128, prof=prof)
            train = ~x.test[:, None] & ~x.led_test[None] & x.ok & (x.zone >= 0)[:, None]
            c = float(cout(y, x.I, train, eps)[train].mean())
            print(nom, "support", support, "coût de réglage", round(c, 4), flush=True)
            if meilleurs is None or c < meilleurs[0]:
                meilleurs = (c, q, coul, eps, support)
            if prof == 1:
                break
        bilans[nom] = meilleurs
        print(nom, "réglé en", round(time.time() - t), "s | support", meilleurs[4], flush=True)
        for k, n in enumerate(x.noms):
            q = meilleurs[1][k]
            print(f"   {n:18s} albédo {math.exp(q[0]):.3f} F0 {math.exp(q[1]):.3f} r {math.exp(q[2]):.3f} w2 {q[3]:.2f} rapport {math.exp(q[4]):.2f} sigma {q[5]:.2f} fond {q[6]:.3f} couleur {meilleurs[2][k].round(2)}", flush=True)
    ech = json.loads(a.echelle.read_text())
    sx, sep = torch.tensor(ech["echelle"], device="cuda")[:119], ech["separation"]
    R = []
    for pose in POSES[x.objet][1]:
        c, q, coul, eps, support = bilans["complet"]
        x.construire(support)
        cache, vrai, neuf, anc1 = lots(x, pose, q, coul)
        _, qd, cd, _, _ = bilans["direct"]
        _, _, _, anc2 = lots(x, pose, qd, cd, spp=4)
        led_test = x.led_test
        zone = x.scene.etiquettes[torch.as_tensor(cache["face_px"], device="cuda").long().clamp_min(0)]
        ligne = {"pose": pose}
        for nom, l in (("neuf", neuf), ("ancien", anc1), ("ancien, réglé en direct", anc2)):
            teinte = couleur_par_cellule(vrai, l, ~led_test) if x.objet == "rock" else None
            e = erreurs(vrai, l, led_test, zone, x.K, eps, teinte)
            if teinte is not None:
                l = replace(l, Y=l.Y * teinte[vrai.cellule][:, None], Ya=l.Ya * teinte[:, None, None])
            dx = ((descripteurs(l)[0] - descripteurs(vrai)[0]) / sx).clamp(-10, 10)
            b = (vrai.grille // vrai.W // 8) * 10_000 + vrai.grille % vrai.W // 8
            _, i, n = b.unique(return_inverse=True, return_counts=True)
            moy = torch.zeros(len(n), dx.shape[1], device="cuda").index_add_(0, i, dx) / n[:, None]
            ec, bi = float((dx**2).mean().sqrt()) / sep, float(((moy**2).mean(1) * n).sum() / n.sum()) ** 0.5 / sep
            ligne[nom] = {"erreurs": e, "ecart": ec, "biais": bi}
            print(f"pose {pose} {nom:24s} erreur médiane {e[0][0]:.3f} moyenne {e[0][1]:.3f} | canaux : écart {ec:.3f} biais {bi:.3f} | par zone", [(n_, z[0]) for n_, z in zip(x.noms, e[1:]) if z], flush=True)
            if nom != "ancien, réglé en direct":
                torch.save({"Y": l.Y.half().cpu(), "Ya": l.Ya.half().cpu()}, a.sortie / f"{x.objet}_p{pose:02d}.{nom}")
        torch.save({"cache": cache, "Y": vrai.Y.half().cpu()}, a.sortie / f"{x.objet}_p{pose:02d}.vrai", pickle_protocol=4)
        R.append(ligne)
    (a.sortie / f"{x.objet}.json").write_text(json.dumps({"objet": x.objet, "zones": x.noms, "bilans": {k: [v[0], v[1].tolist(), v[2].tolist(), v[3], v[4]] for k, v in bilans.items()}, "poses": R}, ensure_ascii=False, indent=1))
