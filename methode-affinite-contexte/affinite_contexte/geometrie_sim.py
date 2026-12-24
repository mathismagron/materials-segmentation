"""Formes 3D procédurales du simulateur : champs de distance, lancer de rayons, ombres et rebonds sur GPU."""

import math

import torch

from .descripteurs import normer


def rotation(g, dev):
    q = normer(torch.randn(4, generator=g, device=dev))
    w, x, y, z = q
    return torch.stack([torch.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)]),
                        torch.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)]),
                        torch.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)])])


def _boite(p, a, r):
    q = p.abs() - (a - r)
    return q.clamp_min(0).norm(dim=-1) + q.amax(-1).clamp_max(0) - r


def _ellipsoide(p, a):
    k0 = (p / a).norm(dim=-1)
    k1 = (p / (a * a)).norm(dim=-1).clamp_min(1e-6)
    return k0 * (k0 - 1) / k1


def _cylindre(p, r, h, arrondi):
    d = torch.stack([p[..., :2].norm(dim=-1) - (r - arrondi), p[..., 2].abs() - (h - arrondi)], -1)
    return d.clamp_min(0).norm(dim=-1) + d.amax(-1).clamp_max(0) - arrondi


def _tore(p, R, r, plat):
    x = p[..., :2].norm(dim=-1) - R
    return torch.stack([x, p[..., 2] / plat], -1).norm(dim=-1).sub(r) * min(1.0, plat)


def _interp(z, noeuds):
    """Interpolation en cosinus de `noeuds` répartis sur [-1, 1]."""
    t = (z.clamp(-1, 1) + 1) / 2 * (len(noeuds) - 1)
    i = t.floor().clamp(0, len(noeuds) - 2).long()
    f = t - i
    f = (1 - torch.cos(math.pi * f)) / 2
    return noeuds[i] * (1 - f) + noeuds[i + 1] * f


class Forme:
    """Union (lisse ou non) de primitives placées, avec retraits et déformation lente. Unités : mm."""

    def __init__(self, alea, g, dev):
        self.dev = dev
        self.taille = math.exp(alea.uniform(math.log(22), math.log(110)))
        self.pieces, self.creux = [], []
        self.ondes = None
        s = self.taille
        t = lambda *x: torch.tensor(x, dtype=torch.float32, device=dev)
        genre = alea.choices(["assemblage", "bosse", "revolution", "polyedre", "plat", "anneau"],
                             [0.33, 0.13, 0.28, 0.12, 0.08, 0.06])[0]
        self.genre = genre
        self.lien = alea.choice([0.0, 0.0, 0.02, 0.08]) * s
        ident = torch.eye(3, device=dev)
        droit = lambda: ident if alea.random() < 0.6 else rotation(g, dev)
        if genre == "bosse":
            for _ in range(alea.choice([1, 1, 2, 3])):
                a = s * t(alea.uniform(0.5, 1), alea.uniform(0.5, 1), alea.uniform(0.45, 0.9))
                c = s * 0.45 * t(*(alea.uniform(-1, 1) for _ in range(3)))
                self.pieces.append(("ellipsoide", rotation(g, dev), c, (a,)))
            self.lien = 0.15 * s
            self._ondes(alea, g, alea.uniform(0.01, 0.05))
        elif genre == "revolution":
            n = alea.randint(4, 8)
            noeuds = s * (0.35 + 0.5 * torch.rand(n, generator=g, device=dev))
            if alea.random() < 0.3:
                noeuds = noeuds.sort().values
            h = s * alea.uniform(0.35, 1.0)
            coque = s * alea.uniform(0.04, 0.12) if alea.random() < 0.65 else 0.0
            pans = alea.choice([0, 0, 0, 6, 8, 10, 12])
            if coque and alea.random() < 0.5:  # récipient évasé : bol, assiette creuse, saladier
                z = torch.linspace(0, 1, n, device=dev)
                noeuds = s * (0.25 + 0.75 * z ** alea.uniform(0.3, 0.8)) * (1 + 0.04 * torch.randn(n, generator=g, device=dev))
                h, pans = s * alea.uniform(0.2, 0.5), alea.choice([0, 0, 0, 8])
            raideur = float(noeuds.diff().abs().max()) * math.pi / 2 / (2 * h / (n - 1))
            self.pieces.append(("tour", ident, t(0, 0, 0), (noeuds, h, coque, pans, 0.95 / math.sqrt(1 + raideur**2))))
            for _ in range(alea.choice([0, 1, 1, 2])):
                a = alea.uniform(0, 2 * math.pi)
                c = s * t(0.75 * math.cos(a), 0.75 * math.sin(a), alea.uniform(-0.2, 0.4))
                self._piece(alea, g, c, s * alea.uniform(0.12, 0.4), droit)
        elif genre == "polyedre":
            n = alea.choice([8, 12, 20, 40, 66])
            normales = normer(torch.randn(n, 3, generator=g, device=dev))
            offsets = s * (0.7 + 0.25 * torch.rand(n, generator=g, device=dev))
            self.pieces.append(("plans", ident, t(0, 0, 0), (normales, offsets)))
        elif genre == "plat":
            a = s * t(alea.uniform(0.6, 1), alea.uniform(0.6, 1), alea.uniform(0.06, 0.2))
            self.pieces.append(("boite", ident, t(0, 0, 0), (a, float(a.min()) * alea.uniform(0.05, 0.6))))
            for _ in range(alea.randint(0, 5)):
                c = s * t(alea.uniform(-0.6, 0.6), alea.uniform(-0.6, 0.6), alea.uniform(0.05, 0.2))
                self._piece(alea, g, c, s * alea.uniform(0.1, 0.4), droit)
        elif genre == "anneau":
            R = s * alea.uniform(0.55, 0.75)
            self.pieces.append(("tore", ident if alea.random() < 0.5 else rotation(g, dev), t(0, 0, 0),
                                (R, s * alea.uniform(0.08, 0.28), alea.choice([1.0, 1.0, 1.6, 2.5]))))
            for _ in range(alea.randint(0, 5)):
                a = alea.uniform(0, 2 * math.pi)
                self._piece(alea, g, R * t(math.cos(a), math.sin(a), 0), s * alea.uniform(0.15, 0.4), droit)
        else:
            c = t(0, 0, 0)
            for i in range(alea.randint(2, 9)):
                echelle = s * (alea.uniform(0.4, 0.8) if i == 0 else alea.uniform(0.08, 0.5))
                self._piece(alea, g, c, echelle, droit)
                c = self.pieces[alea.randrange(len(self.pieces))][2] + 0.5 * s * normer(torch.randn(3, generator=g, device=dev))
                c = c * min(1.0, float(0.75 * s / c.norm().clamp_min(1e-3)))
        for _ in range(alea.choice([0, 0, 0, 1, 2]) if genre in ("assemblage", "plat", "bosse") else 0):
            c = s * 0.7 * normer(torch.randn(3, generator=g, device=dev))
            self.creux.append((c, s * alea.uniform(0.1, 0.35)))
        if genre in ("assemblage", "revolution", "anneau") and alea.random() < 0.25:
            self._ondes(alea, g, alea.uniform(0.004, 0.02))
        self.rayures = None
        if alea.random() < 0.2:
            pas = alea.uniform(3, 14)
            self.rayures = (normer(torch.randn(3, generator=g, device=dev)), pas, pas * alea.uniform(0.02, 0.08))
        self.rayon = 1.55 * s

    def _piece(self, alea, g, centre, e, droit):
        t = lambda *x: torch.tensor(x, dtype=torch.float32, device=self.dev)
        genre = alea.choices(["boite", "ellipsoide", "cylindre", "tore", "plans"], [0.32, 0.18, 0.32, 0.1, 0.08])[0]
        if genre == "boite":
            a = e * t(*(alea.uniform(0.3, 1) for _ in range(3)))
            p = (a, float(a.min()) * alea.uniform(0.03, 0.7))
        elif genre == "ellipsoide":
            p = (e * t(*(alea.uniform(0.5, 1) for _ in range(3))),)
        elif genre == "cylindre":
            r, h = e * alea.uniform(0.2, 1), e * alea.uniform(0.15, 1)
            p = (r, h, min(r, h) * alea.uniform(0.02, 0.6))
        elif genre == "tore":
            p = (e * 0.75, e * alea.uniform(0.1, 0.25), 1.0)
        else:
            n = alea.choice([8, 12, 20])
            p = (normer(torch.randn(n, 3, generator=g, device=self.dev)),
                 e * (0.6 + 0.3 * torch.rand(n, generator=g, device=self.dev)))
        self.pieces.append((genre, droit(), centre, p))

    def _ondes(self, alea, g, amplitude):
        k = torch.randn(6, 3, generator=g, device=self.dev) * alea.uniform(1.0, 3.0) / self.taille
        self.ondes = (k, 6.28 * torch.rand(6, generator=g, device=self.dev), amplitude * self.taille / 6**0.5)

    def distances(self, p):
        """Distance signée approchée [N] et numéro de pièce [N]."""
        ds = []
        for genre, R, c, a in self.pieces:
            x = (p - c) @ R
            if genre == "boite":
                d = _boite(x, *a)
            elif genre == "ellipsoide":
                d = _ellipsoide(x, *a)
            elif genre == "cylindre":
                d = _cylindre(x, *a)
            elif genre == "tore":
                d = _tore(x, *a)
            elif genre == "plans":
                d = torch.maximum((x @ a[0].T - a[1]).amax(-1), x.norm(dim=-1) - 1.4 * a[1].max())  # jamais ouvert
            else:
                noeuds, h, coque, pans, pente = a
                r = x[..., :2].norm(dim=-1)
                if pans:
                    phi = torch.atan2(x[..., 1], x[..., 0])
                    pas = 2 * math.pi / pans
                    r = r * torch.cos(torch.remainder(phi, pas) - pas / 2) / math.cos(pas / 2) ** 0.5
                bord = pente * (r - _interp(x[..., 2] / h, noeuds))
                if coque:
                    creux = torch.maximum(bord + coque, coque - h - x[..., 2])  # intérieur, au-dessus du fond
                    bord = torch.maximum(bord, -creux)
                d = torch.maximum(bord, x[..., 2].abs() - h)
            ds.append(d)
        ds = torch.stack(ds)
        d, i = ds.min(0)
        if self.lien > 0 and len(ds) > 1:
            d = -self.lien * torch.logsumexp(-ds / self.lien, 0)
        for c, r in self.creux:
            d = torch.maximum(d, r - (p - c).norm(dim=-1))
        if self.ondes is not None:
            k, phi, a = self.ondes
            d = 0.85 * (d - a * torch.cos(p @ k.T + phi).sum(-1))
        if self.rayures is not None:
            n, pas, creux = self.rayures
            d = 0.8 * (d + creux * ((torch.cos(6.2832 * (p @ n) / pas) - 0.7) * 5).clamp(0, 1))
        return d, i

    def toucher(self, o, d, tmax, pas_max=72, eps=0.04):
        """Distance au premier contact, et de quoi y lire la normale et la pièce (rien ici : elles viennent du champ)."""
        return self.tracer(o, d, tmax, pas_max, eps), None

    def piece(self, p, contact=None):
        return self.distances(p)[1]

    def faces(self, p, i):
        """Numéro de face plane de chaque point, par pièce : pans d'un polyèdre, côtés d'une boîte ou d'une tour."""
        f = torch.zeros_like(i)
        for k, (genre, R, c, a) in enumerate(self.pieces):
            ici = i == k
            x = (p[ici] - c) @ R
            if genre == "plans":
                n = (x @ a[0].T - a[1]).argmax(-1)
            elif genre == "boite":
                q = x / a[0]
                n = q.abs().argmax(-1)
                n = 2 * n + (q.gather(-1, n[..., None])[..., 0] > 0).long()
            elif genre == "tour" and a[3]:
                n = torch.remainder(torch.atan2(x[..., 1], x[..., 0]) / (2 * math.pi) * a[3], a[3]).long()
            else:
                n = torch.zeros(len(x), dtype=torch.long, device=p.device)
            f[ici] = n + 97 * k
        return f

    def normales(self, p, contact=None, e=0.06):
        s = torch.tensor([[1, -1, -1], [-1, -1, 1], [-1, 1, -1], [1, 1, 1]], dtype=p.dtype, device=p.device)
        return normer(sum(v * self.distances(p + e * v)[0][:, None] for v in s))

    def tracer(self, o, d, tmax, pas_max=72, eps=0.04):
        """Distance au premier contact (inf si aucun), pour des directions unitaires."""
        b = (o * d).sum(-1)
        c = (o * o).sum(-1) - self.rayon**2
        disc = b * b - c
        t0 = (-b - disc.clamp_min(0).sqrt()).clamp_min(0)
        t1 = torch.minimum(-b + disc.clamp_min(0).sqrt(), tmax)
        sortie = torch.full_like(b, float("inf"))
        i = torch.nonzero((disc > 0) & (t1 > t0))[:, 0]
        o, d, t, fin = o[i], d[i], t0[i], t1[i]
        for k in range(pas_max):
            if not len(i):
                break
            v = self.distances(o + d * t[:, None])[0]
            touche = v < eps
            t = torch.where(touche, t, t + 0.92 * v)
            sortie[i[touche]] = t[touche]
            if k % 4 == 3 or k == 0:
                vivant = ~touche & (t < fin)
                i, o, d, t, fin = i[vivant], o[vivant], d[vivant], t[vivant], fin[vivant]
        return sortie
