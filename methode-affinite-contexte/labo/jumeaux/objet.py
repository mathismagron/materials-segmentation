"""Un vrai objet prêt à être refait : ses photos, ses caméras, ses lampes et son maillage, dans la forme que lit le traceur (`labo.sim2.traceur`).

Tout est dans un repère droit (z vertical) centré sur l'objet, pour pouvoir poser un support. Les valeurs sont des radiances sans la couleur des lampes : `photo / echelle_rvb`.
La vérité ne sert ici qu'à fabriquer des copies de diagnostic, une matière par matière annotée. Aucune de ces copies n'entre dans un apprentissage.
"""

import json
import os

import numpy as np
import torch

os.environ.setdefault("RAYONS", "carte")

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.lecture import charger_scene, racine
from labo.sim2 import traceur as T
from labo.sim2.reel import normales_sommets, repere

GAIN = {"martine": 1.15}  # E079 : la sphère mate qui calibre les lampes n'a pas un albédo de 1
METAUX = ("alumin", "laiton", "acier", "bronze", "cuivre", "nickel", "metal", "métal", "chrome", "argent", "titane", "etain")
DEV = "cuda"


def t(x, d=torch.float32):
    return torch.as_tensor(np.asarray(x), dtype=d, device=DEV)


def alleger(v, f, e, pas):
    """Sommets réunis par cubes de `pas` mm. Rend v, f, e."""
    v, f, e = t(v), t(f, torch.long), t(e, torch.long)
    g = torch.floor((v - v.min(0).values) / pas).long()
    _, inv = ((g[:, 0] * 200_003 + g[:, 1]) * 200_003 + g[:, 2]).unique(return_inverse=True)
    n = torch.bincount(inv).float()[:, None]
    w = torch.zeros(len(n), 3, device=DEV).index_add_(0, inv, v) / n
    f = inv[f]
    ok = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    return w.cpu().numpy(), f[ok].cpu().numpy(), e[ok].cpu().numpy()


def verite(jeu, objet, n):
    """Matière de chaque face (1, 2...) et noms. Sans vérité : une seule matière."""
    for d in (racine() / jeu / objet / "verite",):
        if (d / "materiau_faces.npy").exists():
            e = np.load(d / "materiau_faces.npy").astype(int)
            assert len(e) == n, (len(e), n)
            e = np.where(e == 255, 0, e)
            return e, ["incertain", *(m["nom"] for m in json.loads((d / "materiaux.json").read_text(encoding="utf-8"))["materiaux"])]
    return np.ones(n, int), ["incertain", objet]


class Objet:
    def __init__(self, jeu, objet, tier, pas=None, lissage=6, lire_verite=True):
        self.jeu, self.nom = jeu, objet
        self.s = s = charger_scene(jeu, objet, tier)
        v, f = np.asarray(s.rayons.sommets), np.asarray(s.rayons.faces)
        e, noms = verite(jeu, objet, len(f)) if lire_verite else (np.ones(len(f), int), ["incertain", objet])
        if pas:
            v, f, e = alleger(v, f, e, pas)
        self.Q = repere(s.haut) if np.linalg.norm(s.haut) > 0 else np.eye(3)
        self.centre = v.mean(0, dtype=np.float64)
        v = ((v - self.centre) @ self.Q.T).astype(np.float32)
        presentes = np.unique(e)
        self.e, self.noms = np.searchsorted(presentes, e), [noms[i] if i < len(noms) else str(i) for i in presentes]
        self.numeros = presentes
        self.K = len(presentes)
        self.metal = np.array([any(m in n.lower() for m in METAUX) for n in self.noms])
        nf = len(f)
        plein = lambda x, *d: np.broadcast_to(np.float16(x), (3 * nf, *d))
        n = normales_sommets(v, f, lissage)
        self.geo = {"v": v, "f": f, "n": n, "e": self.e.astype(np.uint8), "rho": plein(0.4, 3), "f0": plein(0.04, 3), "r1": plein(0.5), "r2": plein(1), "m": plein(0), "uv": plein(0, 2)}
        pose_sur = np.linalg.norm(s.haut) > 0 and np.isfinite(s.sol)
        self.desc = {"mats": [self.fiche(m) for m in self.metal], "support": {"z": float(v[:, 2].min()) - 0.05, "rayon": 260.0, "albedo": 0.02} if pose_sur else None, "cible": [0, 0, 0]}
        self.piece = (0.02 if pose_sur else 0.0, 0.0)  # albédo du support, lueur de la pièce
        self.scene = T.Scene(self.desc, self.geo)
        self.ech = t(echelle_rvb())
        self.gain = GAIN.get(jeu, 1.0)
        self.L = len(s.leds["I0"])
        self.sol = (s.sol - self.centre @ s.haut) if np.isfinite(s.sol) and np.linalg.norm(s.haut) > 0 else -1e9

    @staticmethod
    def fiche(metal):
        return {"metal": float(metal), "w2": 0.3, "sigma": 0.3, "sheen": 0.0, "vernis": 0.0, "aniso": 0.0, "fond": float(metal), "creux": 0.0}

    def camera(self, k):
        """(R, C, focales, centre, lampes, axes) de la pose `k`."""
        s = self.s
        R, C = self.Q @ s.R[k], self.Q @ (s.C[k] - self.centre)
        if getattr(s, "K", None) is not None:
            K = s.K[k]
            foc, cen = (float(K[0, 0]), float(K[1, 1])), (float(K[0, 2]), float(K[1, 2]))
        else:
            foc, cen = (float(s.f), float(s.f)), (float(s.cx), float(s.cy))
        p, a = s.leds_monde(k)
        return R, C, foc, cen, (p - self.centre) @ self.Q.T, np.asarray(a) @ self.Q.T

    def vue(self, k, pixels=None, marge=12):
        """Pixels de l'objet et ce qu'on y lit. `pixels` : nombre tiré au hasard, rien pour tous. Rend un dict : pix, I [n, L, 3], ok [n, L], P, N, face, l [n, L, 3], e [n, L], cadre."""
        s = self.s
        m = s.masque(k)
        y, x = np.nonzero(m)
        cadre = (max(int(y.min()) - marge, 0), min(int(y.max()) + 1 + marge, m.shape[0]), max(int(x.min()) - marge, 0), min(int(x.max()) + 1 + marge, m.shape[1]))
        im, brut = s.pile(k, cadre)
        if pixels and pixels < len(y):
            i = np.random.default_rng(k).choice(len(y), pixels, replace=False)
            y, x = y[i], x[i]
        I = torch.as_tensor(im[:, y - cadre[0], x - cadre[2]], device=DEV).transpose(0, 1) / self.ech
        ok = torch.as_tensor(brut[:, y - cadre[0], x - cadre[2]].T < 0.9, device=DEV) & ~torch.as_tensor(np.asarray(s.exclues[k]), device=DEV)[None]
        pix = t(np.stack([x, y], 1))
        g = self.geometrie(k, pix)
        g["ok"], g["sain"] = ok & g["vu"], ok & (g["face"] >= 0)[:, None]
        return {"k": k, "pix": pix, "I": I, "cadre": cadre, "x": x, "y": y, **g}

    def geometrie(self, k, pix):
        from labo.sim2.mesurer import eclaires

        R, C, foc, cen, Lp, La = self.camera(k)
        d = torch.cat([(pix - t(cen)) / t(foc), torch.ones(len(pix), 1, device=DEV)], 1) @ t(R).T
        d = d / d.norm(dim=1, keepdim=True)
        mo = self.scene.maillage_objet
        face, dist = mo.premier(t(C).expand_as(d), d)
        touche = face >= 0
        P = torch.where(touche[:, None], t(C) + d * torch.where(touche, dist, 0.0)[:, None], 0.0)
        f = face.clamp_min(0)
        som = mo.v[mo.f[f]]
        w = torch.stack([torch.linalg.cross(som[:, (j + 1) % 3] - P, som[:, (j + 2) % 3] - P).norm(dim=1) for j in range(3)], 1)
        N = torch.nn.functional.normalize((self.scene.N.torch().view(-1, 3)[mo.f[f]] * w[..., None]).sum(1), dim=1)
        N = torch.where((N * d).sum(1, keepdim=True) > 0, -N, N)
        l = t(Lp)[None] - P[:, None]
        r = l.norm(dim=2)
        l = l / r[..., None]
        mu, I0 = t(self.s.leds["mu"]), t(self.s.leds["I0"]) * self.gain
        E = I0 * (-(l * t(La)[None]).sum(2)).clamp_min(1e-9) ** mu / r**2
        vu = eclaires(mo, t(Lp), -1e9 if self.sol < -1e8 else self.sol, P, N) & touche[:, None]
        return {"face": torch.where(touche, face, -1), "P": P, "N": N, "l": l, "E": E, "vu": vu, "v": -d, "mat": torch.where(touche, self.scene.matiere[f], -1)}

    def coordonnees(self, graine=0):
        """Texture en mm, projetée selon l'axe dominant de chaque face, tournée et décalée par matière."""
        mo, h = self.scene.maillage_objet, np.random.default_rng(graine)
        tri = mo.v[mo.f]
        axe = torch.linalg.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]).abs().argmax(1)
        uv = tri.gather(2, torch.tensor([[1, 2], [0, 2], [0, 1]], device=DEV)[axe][:, None].expand(-1, 3, -1))
        b, d = t(np.where(h.random(self.K) < 0.6, 0.0, h.uniform(0, np.pi, self.K)))[self.scene.matiere.long()], t(h.uniform(0, 300, (self.K, 2)))[self.scene.matiere.long()]
        c, s = b.cos()[:, None], b.sin()[:, None]
        return torch.stack([c * uv[..., 0] - s * uv[..., 1], s * uv[..., 0] + c * uv[..., 1]], -1) + d[:, None]

    def poser(self, mats, couleurs, tuiles=None, uv=None):
        """Écrit les matières. `tuiles` : par matière, rien ou la référence d'une tuile de la banque (`labo.sim2.banque`), posée avec les coordonnées `uv`. `mats` : liste de dicts (r1, r2, w2, f0 [3], sigma, sheen, sheen_r, vernis, vernis_r, metal). `couleurs` [K, 3], ou [faces, 3] pour la lumière renvoyée par l'objet."""
        sc = self.scene
        nf = sc.n_objet
        P = torch.zeros(self.K, 8, device=DEV)
        tab = torch.zeros(self.K + 1, T.N_MAT, device=DEV)
        for i, m in enumerate(mats):
            P[i, 3], P[i, 4:7], P[i, 7] = m["r1"], t(m["f0"]), m["r2"]
            for a in ("metal", "w2", "sigma", "sheen", "sheen_r", "vernis", "vernis_r", "halo_n", "rebond", *T.VARIE):
                tab[i, T.SUR[a]] = float(m.get(a, {"sheen_r": 0.4, "vernis_r": 0.06}.get(a, 0.0)))
            tab[i, T.SUR["fond"]], tab[i, T.SUR["ampA"]] = float(m["metal"]), float(m.get("ampA", 1.0))
            tab[i, T.SUR["lambert"]] = float(m.get("lambert", 0.0))  # vraie matière mesurée : un mat pour le traceur, corrigé ensuite
            if "sss_mm" in m:
                tab[i, T.SUR["sss"]] = float(m["sss_mm"])
        sc.varie = any(m.get("phase") for m in mats)
        sc.rebond = any(m.get("rebond") for m in mats)
        sc.sss = any(m.get("sss_mm") for m in mats)
        self.dessous = torch.tensor([bool(m.get("sss_mm")) for m in mats], device=DEV)
        gros, d = [], 0
        for i, ref in enumerate(tuiles or []):
            if ref:
                from labo.sim2.banque import Fiches

                x = T.Scene.gpu(tuple(ref))
                tab[i, T.SUR["tA"]], tab[i, T.SUR["nA"]], tab[i, T.SUR["cA"]] = d, x.shape[0], 1 / (mats[i].get("coteA") or Fiches.lire(tuple(ref), "cote"))
                gros.append(x.half().reshape(-1))
                d += x.shape[0] ** 2
        sc.tuiles = T.dr.cuda.ad.Float16(torch.cat(gros) if gros else torch.zeros(8, device=DEV, dtype=torch.float16))
        tab[self.K, T.SUR["lambert"]] = 1
        c = sc.coins_t
        e = sc.matiere.long()
        c[:nf, :, :8] = P[e][:, None]
        couleurs = t(couleurs) if not torch.is_tensor(couleurs) else couleurs
        c[nf:, :, :3], sc.lueur = self.piece
        c[:nf, :, 8:12] = 0
        if uv is not None:
            c[:nf, :, 8:10] = uv
        c[:nf, :, :3] = (couleurs[e] if len(couleurs) == self.K else couleurs)[:, None]
        sc.coins, sc.table = T.tampon(c), T.tampon(tab)

    def tracer(self, k, pix, spp, graine=0, releve=None, flou=0.0, mat=None, **o):
        """`mat` [n] : matière de chaque pixel. Celles où la lumière entre sous la surface reçoivent `T.SOUS` fois plus de rayons, comme en production."""
        R, C, foc, cen, Lp, La = self.camera(k)
        f = lambda q, n, g, r: T.tracer(self.scene, R[None], C[None], foc, cen, Lp[None], La[None], self.s.leds["mu"], self.s.leds["I0"] * self.gain, q, torch.zeros(len(q), dtype=torch.long, device=DEV), spp=n, graine=g,
                                        releve=r, flou=flou, **o)[0]
        y = f(pix, spp, graine, releve)
        if mat is not None and self.scene.sss:
            i = torch.nonzero(self.dessous[mat.clamp_min(0)] & (mat >= 0))[:, 0]
            if len(i):
                y[i] = (y[i] + (T.SOUS - 1) * f(pix[i], (T.SOUS - 1) * spp, graine + 7919, {a: b[i] if torch.is_tensor(b) else b for a, b in releve.items()} if releve else None)) / T.SOUS
        return y
