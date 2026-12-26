"""Reliefs (couche A) et états (couche B) procéduraux : une fonction par famille, appelée par `fabriquer(nom, graine) -> Tuile`.

Tout est périodique par construction : fréquences entières de la tuile, motifs répétés un nombre entier de fois, tampons et traits repliés sur les bords.
Les longueurs sont des millimètres. `NOMS` donne pour chaque famille (genre, substances admises, description).
"""

import zlib
from types import SimpleNamespace

import numpy as np
from scipy import fft

from labo.sim2.tuile import Tuile

F = np.float32
TAU = F(2 * np.pi)
NOMS, _FABRIQUES = {}, {}


def _famille(genre, sur, description):
    def poser(f):
        nom = f.__name__.strip("_")
        NOMS[nom], _FABRIQUES[nom] = (genre, tuple(sur.split()), description), f
        return f
    return poser


def fabriquer(nom, graine, n=1024):
    """La tuile `nom` tirée de `graine`, toujours la même. `n` : 256, 512, 1024 ou 2048 points de côté."""
    genre, sur, description = NOMS[nom]
    a = _Atelier(np.random.default_rng([zlib.crc32(nom.encode()), int(graine)]), n)
    d = _FABRIQUES[nom](a)
    d = {k: v if np.ndim(v) < 2 else np.asarray(v, F) for k, v in d.items() if v is not None}
    cartes = [v for v in d.values() if np.ndim(v) >= 2]
    if "h" in d:  # au-delà, le relief cacherait la surface : une carte de hauteur ne le montre plus
        q = d["h"][::4]
        raide = np.sqrt(((np.roll(q, -1, 1) - q) ** 2).mean() + ((np.roll(d["h"], -1, 0)[::4] - q) ** 2).mean()) / a.p
        if raide > 0.85:
            d["h"] = d["h"] * F(0.85 * (raide / 0.85) ** 0.25 / raide)
    di, dj = _couture(cartes, a.rng, 0), _couture(cartes, a.rng, 1)
    d = {k: v if np.ndim(v) < 2 else np.roll(v, (-di, -dj), (0, 1)) for k, v in d.items()}
    centrer = lambda x: None if x is None else (x - x.mean((0, 1), dtype=np.float64)).astype(F)
    s = d.get("s")
    return Tuile(nom=f"{nom}-{graine}", famille=description, cote=float(a.cote), h=centrer(d.get("h")), r=centrer(d.get("r")), c=centrer(d.get("c")),
                 s=None if s is None else np.minimum(s, 0).astype(F), periode=float(d.get("periode", 0)), creux=float(d.get("creux", 0)), genre=genre, sur=sur)


def _couture(cartes, rng, axe):
    """Où couper la tuile périodique : la ligne la plus calme parmi seize tirées au hasard, pour qu'aucun bord de motif ne tombe sur le raccord."""
    n = len(cartes[0])
    q = rng.integers(0, n, 16)
    note = 0
    for x in cartes:
        d = np.abs(x.take(q, axe) - x.take(q - 1, axe)).mean(tuple(k for k in range(x.ndim) if k != axe))
        note = np.maximum(note, d / (d.mean() + 1e-9))
    return int(q[np.argmin(note)])


# ---------------------------------------------------------------------------------------------------------------------------------------------- outils


def _marche(x, a, b):
    """0 sous a, 1 au-dessus de b, lisse entre les deux (b < a retourne la marche)."""
    t = np.clip((x - F(a)) / F(b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _tri(p):
    """Triangle de période 1, 0 en p entier et 1 en p demi-entier."""
    return 1 - np.abs(2 * (p - np.floor(p)) - 1)


def _dome(x, y=0):
    """Section ronde : 1 au centre, 0 au rayon 1."""
    return np.sqrt(np.clip(1 - x * x - y * y, 0, 1))


class _Atelier:
    """La grille de la tuile et son hasard."""

    def __init__(self, rng, n):
        self.rng, self.n = rng, n

    def grille(self, cote):
        n = self.n
        self.cote, self.p = float(cote), float(cote) / n
        self.t = ((np.arange(n) + 0.5) / n).astype(F)
        self.U, self.V = np.broadcast_to(self.t[None], (n, n)), np.broadcast_to(self.t[:, None], (n, n))
        self.ku, self.kv = (np.arange(n // 2 + 1) / cote).astype(F)[None], (np.fft.fftfreq(n, 1 / n) / cote).astype(F)[:, None]
        return self

    def u(self, a, b):
        return float(self.rng.uniform(a, b))

    def lu(self, a, b):
        """Tirage uniforme en logarithme."""
        return float(np.exp(self.rng.uniform(np.log(a), np.log(b))))

    def un(self, *choix):
        return choix[self.rng.integers(len(choix))]

    def oui(self, p=0.5):
        return bool(self.rng.random() < p)

    def nb(self, pas, multiple=1):
        """Nombre entier de motifs de `pas` mm dans la tuile, multiple de `multiple`."""
        return max(1, round(self.cote / pas / multiple)) * multiple

    def ton(self, clair, chroma=0.0):
        """Logarithme d'une teinte : `clair` sur les trois canaux et un écart de couleur au hasard."""
        k = self.rng.normal(size=3)
        k -= k.mean()
        return clair + chroma * k / (np.abs(k).max() + 1e-6)

    def bruit(self, lo, hi, pente=0.0, fil=None, axe=1):
        """Bruit gaussien périodique d'écart-type 1, longueurs d'onde de lo à hi mm, amplitude en f^-pente.

        `fil` : longueur en mm de stries couchées le long de u (axe 1) ou de v (axe 0), lo et hi valent alors en travers."""
        n, lo, hi = self.n, max(lo, 2.2 * self.p), max(hi, lo * 1.2)
        borne = lambda l: int(min(n // 2 - 1, np.ceil(1.35 * self.cote / l) + 2))
        mu, mv = (borne(lo),) * 2 if fil is None else (borne(2 * fil), borne(lo))[:: 1 if axe == 1 else -1]
        iv = np.r_[0 : mv + 1, n - mv : n]
        ku, kv = self.ku[:, : mu + 1], self.kv[iv]
        z = self.rng.standard_normal((len(iv), mu + 1, 2), dtype=F)
        if fil is None:
            f = np.sqrt(ku * ku + kv * kv)
            g = 1.0
        else:
            f, g = (np.abs(kv), np.exp(-((2 * ku * F(fil)) ** 2))) if axe == 1 else (ku, np.exp(-((2 * kv * F(fil)) ** 2)))
        g = g * np.exp(-0.7 * (F(lo) * f) ** 4) * (1 - np.exp(-((F(hi) * f) ** 4)))
        if pente:
            g = g * np.maximum(f, F(0.5 / self.cote)) ** F(-pente)
        s = np.zeros((n, n // 2 + 1), np.complex64)
        s[iv, : mu + 1] = (z[..., 0] + 1j * z[..., 1]) * g
        x = fft.irfft2(s, (n, n))
        return x / (x.std() + 1e-12)

    def frere(self, x):
        """Un autre tirage du même bruit isotrope, presque gratuit : transposé et décalé."""
        return np.roll(x.T, (self.n // 3 + 7, self.n // 5 + 3), (0, 1))

    def filtre(self, x, *termes):
        """Convolutions gaussiennes de x en une seule transformée. termes : sigma en mm. Rend une carte par sigma."""
        X, s = fft.rfft2(x), []
        for t in termes:
            q = F(-2 * (np.pi * t) ** 2)
            s.append(fft.irfft2(X * (np.exp(q * self.kv**2) * np.exp(q * self.ku**2)), (self.n, self.n)))
        return s if len(s) > 1 else s[0]

    def pente(self, h, p):
        """h ramené à une pente quadratique moyenne p."""
        g = h[::3]
        b = h[(np.arange(0, self.n, 3) + 1) % self.n] - g
        a = np.roll(g, -1, 1) - g
        return h * F(p * self.p / np.sqrt((a * a).mean() + (b * b).mean() + 1e-20))

    def onde(self, P, hi=5.0):
        """Bruit surtout lent, pour déformer un réseau de pas P sans le replier."""
        return self.bruit(0.7 * P, hi * P, 1.6)

    def cellules(self, pas, pas_v=None, gigue=0.85, onde=None, ond=0.15, decal=0.0):
        """Cellules de Worley, une graine par case. Rend f1, f2 (en cases), le numéro de la cellule et le vecteur (dx, dy) à sa graine."""
        n, nu, nv = self.n, self.nb(pas), self.nb(pas_v or pas, 2 if decal else 1)
        J = ((self.rng.random((2, nv, nu)) - 0.5) * gigue + 0.5).astype(F)
        J[0, 1::2] += F(decal)
        x, y = self.t * nu, self.t * nv
        ix, iy = np.floor(x).astype(int), np.floor(y).astype(int)
        fx, fy = (x - ix)[None], (y - iy)[:, None]
        if onde is not None:
            fx, fy = fx + F(ond) * onde, fy + F(ond) * self.frere(onde)
        fx, fy = np.broadcast_to(fx, (n, n)), np.broadcast_to(fy, (n, n))
        f1 = np.full((n, n), F(9))
        f2, num, vois = f1.copy(), np.zeros((n, n), np.int32), [(b, c) for b in (-1, 0, 1) for c in ((-2, -1, 0, 1) if decal else (-1, 0, 1))]
        for i in range(0, n, 32):  # par bandes, pour rester dans le cache
            s = slice(i, i + 32)
            g1, g2, q = f1[s], f2[s], num[s]
            for e, (b, c) in enumerate(vois):
                l, k = (iy[s] + b) % nv, (ix + c) % nu
                dx, dy = J[0][l][:, k], J[1][l][:, k]
                dx += F(c)
                dx -= fx[s]
                dy += F(b)
                dy -= fy[s]
                dx *= dx
                dy *= dy
                dx += dy
                m = dx < g1
                np.minimum(g2, np.maximum(dx, g1), out=g2)
                np.minimum(g1, dx, out=g1)
                q[m] = e
        b, c = (np.array(v)[num] for v in zip(*vois))
        l, k = (iy[:, None] + b) % nv, (ix[None] + c) % nu
        num = l * nu + k
        ex, ey = J[0].ravel().take(num) + c.astype(F) - fx, J[1].ravel().take(num) + b.astype(F) - fy
        return SimpleNamespace(f1=np.sqrt(f1), f2=np.sqrt(f2), num=num, dx=ex, dy=ey, nb=nu * nv, pu=self.cote / nu, pv=self.cote / nv)

    def lire(self, cellule, x, y):
        """Lecture bilinéaire d'une cellule périodique [mh, mw] aux coordonnées x, y comptées en cellules."""
        mh, mw = cellule.shape
        x, y = (x - np.floor(x)) * mw, (y - np.floor(y)) * mh
        i, j = np.floor(y).astype(np.int32), np.floor(x).astype(np.int32)
        gx, gy = x - j, y - i
        i %= mh
        j %= mw
        c, i1, j1 = cellule.ravel(), np.where(i + 1 == mh, 0, i + 1) * mw, np.where(j + 1 == mw, 0, j + 1)
        i = i * mw
        return (c.take(i + j) * (1 - gx) + c.take(i + j1) * gx) * (1 - gy) + (c.take(i1 + j) * (1 - gx) + c.take(i1 + j1) * gx) * gy

    def paver(self, cellule, nu, nv, jeu=0.05, long=3.0):
        """Répète une cellule nu x nv fois, coordonnées remuées de `jeu` cellule sur `long` cellules. Rend la carte et les coordonnées X, Y."""
        w = self.bruit(long * self.cote / max(nu, nv), 4 * long * self.cote / max(nu, nv)) * F(jeu)
        X, Y = nu * self.U + w, nv * self.V + self.frere(w)
        return self.lire(cellule, X, Y), X, Y

    def traits(self, x0, y0, angle, longueur, courbure=0.0, tremble=0.0, fuseau=0.15, serre=0.8):
        """Points de traits courbes (mm) et leur poids : (x, y, w) de forme [traits, points]. fuseau : part effilée à chaque bout."""
        x0, y0, angle, longueur, courbure = (np.broadcast_to(np.asarray(v, F), np.shape(x0))[:, None] for v in (x0, y0, angle, longueur, courbure))
        m = int(max(8, np.ceil(longueur.max() / (serre * self.p))))
        t = np.linspace(0, 1, m, dtype=F)[None]
        ds = longueur / m
        q = angle + courbure * longueur * (t - 0.5)
        if tremble:
            k = self.rng.normal(size=(2, len(x0), 4, 1)).astype(F)
            f = np.arange(1, 5, dtype=F)[None, :, None]
            q = q + F(tremble) * ((k[0] * np.cos(TAU * f * t[:, None] / 2) + k[1] * np.sin(TAU * f * t[:, None] / 2)) / f).sum(1)
        w = ds * (np.clip(np.minimum(t, 1 - t) / F(fuseau), 0, 1) if fuseau else 1.0)
        return x0 + np.cumsum(np.cos(q) * ds, 1), y0 + np.cumsum(np.sin(q) * ds, 1), np.broadcast_to(w, q.shape) + 0 * q

    def semer(self, x, y, w):
        """Densité périodique (par mm^2) de points pesés, posés entre les quatre nœuds voisins."""
        n = self.n
        x, y, w = (np.ravel(v).astype(F) for v in np.broadcast_arrays(x, y, w))
        x, y = x / F(self.p) - F(0.5), y / F(self.p) - F(0.5)
        j, i = np.floor(x), np.floor(y)
        gx, gy = x - j, y - i
        j, i = j.astype(np.int64) % n, i.astype(np.int64) % n
        j1, i1 = (j + 1) % n, (i + 1) % n
        k = np.concatenate([i * n + j, i * n + j1, i1 * n + j, i1 * n + j1])
        q = np.concatenate([w * (1 - gx) * (1 - gy), w * gx * (1 - gy), w * (1 - gx) * gy, w * gx * gy])
        return (np.bincount(k, q, n * n).reshape(n, n) / self.p**2).astype(F)

    def lignes(self, traits, *sigmas):
        """Cartes de traits de largeur sigma (mm), 1 au milieu d'un trait isolé de poids plein."""
        s = self.filtre(self.semer(*traits), *[np.hypot(q, 0.35 * self.p) for q in sigmas])
        s = s if isinstance(s, list) else [s]
        s = [x * F(q * np.sqrt(2 * np.pi)) for x, q in zip(s, sigmas)]
        return s if len(s) > 1 else s[0]

    def tampons(self, x, y, rayon, f, sortie=None, mode="max"):
        """Pose f(k, dx, dy) (mm) dans une fenêtre de demi-côté rayon[k] autour de chaque point, par maximum ou par somme."""
        n, p = self.n, self.p
        s = np.zeros((n, n), F) if sortie is None else sortie
        for k, (a, b, r) in enumerate(zip(x, y, np.broadcast_to(rayon, np.shape(x)))):
            m = min(int(r / p) + 1, n // 2 - 1)
            j, i = int(a / p), int(b / p)
            q = np.arange(-m, m + 1)
            z = f(k, ((q + j + 0.5) * p - a).astype(F)[None], ((q + i + 0.5) * p - b).astype(F)[:, None])
            for i0, i1 in _plages(i - m, i + m + 1, n):
                for j0, j1 in _plages(j - m, j + m + 1, n):
                    v, w = s[i0 % n : (i0 % n) + i1 - i0, j0 % n : (j0 % n) + j1 - j0], z[i0 - i + m : i1 - i + m, j0 - j + m : j1 - j + m]
                    np.maximum(v, w, out=v) if mode == "max" else np.add(v, w, out=v) if mode == "somme" else np.copyto(v, w, where=~np.isnan(w))
        return s

    def points(self, nb):
        """nb points de la tuile. Peu nombreux, ils sont répartis (suite R2 remuée) pour ne pas laisser de grande plage vide."""
        if nb > 80:
            return (self.rng.random((2, nb)) * self.cote).astype(F)
        k = np.arange(nb) * np.array([[0.7548776662], [0.5698402910]]) + self.rng.random((2, 1)) + self.rng.normal(0, 0.22 / np.sqrt(nb), (2, nb))
        return ((k % 1) * self.cote).astype(F)

    def couleur(self, *couches):
        """Somme de couches (masque [n, n], teinte logarithmique [3])."""
        c = np.zeros((self.n, self.n, 3), F)
        for m, t in couches:
            for k in range(3):
                c[..., k] += m * F(t[k] if np.ndim(t) else t)
        return c


def _plages(a, b, n):
    """Découpe [a, b[ aux multiples de n."""
    while a < b:
        c = min(b, (a // n + 1) * n)
        yield a, c
        a = c


def _tisser(a, M, pc, pt, lc=1.0, lt=1.0, plat=0.7, onde=0.45, jeu=0.06, retors=2, tors=0.08, inegal=0.08, biais=False):
    """Tissu de fils de chaîne (le long de v, tous les pc mm) et de trame (tous les pt mm). M[i, j] = 1 quand la chaîne j passe sur la trame i.

    lc, lt : largeur du fil en part du pas. plat : épaisseur sur largeur. onde : montée du fil aux croisements. biais : tissu tourné de 45 degrés."""
    M = np.asarray(M, bool)
    ni, nj = M.shape
    q = np.sqrt(2) if biais else 1
    nu, nv = a.nb(pc * q, nj), a.nb(pt * q, ni)
    pc, pt = a.cote / nu / q, a.cote / nv / q
    U, V = (a.U + a.V, a.V - a.U) if biais else (a.U, a.V)
    w = a.bruit(4 * max(pc, pt), 20 * max(pc, pt))
    X, Y = nu * U + F(jeu) * w, nv * V + F(jeu) * a.frere(w)
    j, i = np.floor(X), np.floor(Y)
    fx, fy = X - j - F(0.5), Y - i - F(0.5)
    j, i = j.astype(np.int32) % nu, i.astype(np.int32) % nv
    S = np.where(np.tile(M, (nv // ni, nu // nj)), F(1), F(-1)).ravel()
    gc, gt = np.abs(fy), np.abs(fx)
    iv, jv = (i + np.where(fy > 0, 1, -1)) % nv, (j + np.where(fx > 0, 1, -1)) % nu
    lisse = lambda t: F(0.5) * _marche(t, 0, 1)
    ici, gc, gt = S.take(i * nu + j), lisse(2 * gc), lisse(2 * gt)
    oc = ici * (1 - gc) + S.take(iv * nu + j) * gc
    ot = -(ici * (1 - gt) + S.take(i * nu + jv) * gt)
    ec, et = (1 + inegal * a.rng.normal(size=k).clip(-2, 2) for k in (nu, nv))
    xc, xt = 2 * fx / (F(lc) * ec.astype(F).take(j)), 2 * fy / (F(lt) * et.astype(F).take(i))
    ep = F(plat * min(pc * lc, pt * lt) / 2)
    zc, zt = (np.sqrt(np.maximum(1 - F(0.86) * x * x, 0)) for x in (xc, xt))
    if tors:
        zc = zc + F(tors) * np.sin(TAU * (F(retors) * Y + F(0.55) * xc)) * zc
        zt = zt + F(tors) * np.sin(TAU * (F(retors) * X + F(0.55) * xt)) * zt
    zc, zt = np.where(np.abs(xc) < 1, zc + F(2 * onde) * oc, F(-1.6)), np.where(np.abs(xt) < 1, zt + F(2 * onde) * ot, F(-1.6))
    sur = zc >= zt
    return SimpleNamespace(h=np.where(sur, zc, zt) * ep, chaine=sur, i=i, j=j, nu=nu, nv=nv, pc=pc, pt=pt, X=X, Y=Y, w=w, vide=np.maximum(zc, zt) < -1.5, ep=float(ep))


def _serge(dessus, dessous, sens=1, pointe=0):
    """Armure sergée. pointe : largeur (fils) des chevrons, 0 pour une diagonale simple."""
    k = dessus + dessous
    if not pointe:
        return [[(sens * i + j) % k < dessus for j in range(k)] for i in range(k)]
    c = [j if j < pointe else 2 * pointe - 1 - j for j in range(2 * pointe)]
    return [[(i + j) % k < dessus for j in c] for i in range(k)]


def _satin(k, pas):
    return [[(j * pas - i) % k != 0 for j in range(k)] for i in range(k)]


def _fils(W, H, fils, m=96, finesse=5):
    """Cellule périodique W x H mm de fils ronds, vue de dessus. fils : dictionnaires x, y, z (mm), r, et en option plat, tors, tours. Rend hauteur et numéro du fil."""
    mw, mh = m, int(max(16, round(m * H / W)))
    pu, pv = W / mw, H / mh
    z, num = np.full((mh, mw), F(-1e3)), np.zeros((mh, mw), F)
    for q, f in enumerate(fils):
        x, y, zz = (np.asarray(v, float) for v in (f["x"], f["y"], f["z"]))
        s = np.r_[0, np.cumsum(np.hypot(np.hypot(np.diff(x), np.diff(y)), np.diff(zz)))]
        r = f["r"]
        t = np.linspace(0, s[-1], int(max(6, np.ceil(s[-1] / (r / finesse)))))
        x, y, zz = np.interp(t, s, x), np.interp(t, s, y), np.interp(t, s, zz)
        tx, ty = np.gradient(x), np.gradient(y)
        nt = np.hypot(tx, ty) + 1e-9
        tx, ty = tx / nt, ty / nt
        plat, tors, tours = f.get("plat", 1.0), f.get("tors", 0.0), f.get("tours", 4)
        for ox in range(int(np.floor(-(x.max() + r) / W)), int(np.ceil((W - x.min() + r) / W)) + 1):
            for oy in range(int(np.floor(-(y.max() + r) / H)), int(np.ceil((H - y.min() + r) / H)) + 1):
                X, Y = x + ox * W, y + oy * H
                for k in np.flatnonzero((X > -r) & (X < W + r) & (Y > -r) & (Y < H + r)):
                    j0, j1, i0, i1 = max(0, int((X[k] - r) / pu)), min(mw, int((X[k] + r) / pu) + 2), max(0, int((Y[k] - r) / pv)), min(mh, int((Y[k] + r) / pv) + 2)
                    if j1 <= j0 or i1 <= i0:
                        continue
                    dx, dy = ((np.arange(j0, j1) + 0.5) * pu - X[k])[None] / r, ((np.arange(i0, i1) + 0.5) * pv - Y[k])[:, None] / r
                    d = 1 - dx * dx - dy * dy
                    e = np.where(d > 0, zz[k] + r * plat * np.sqrt(np.maximum(d, 0)), -1e3)
                    if tors:
                        e = e + r * tors * np.sin(2 * np.pi * (tours * t[k] / s[-1] + 0.5 * (tx[k] * dy - ty[k] * dx)))
                    v = z[i0:i1, j0:j1]
                    m1 = e > v
                    v[m1] = e[m1]
                    num[i0:i1, j0:j1][m1] = q
    vide = z < -900
    if vide.any():  # entre les fils, un fond juste sous le fil le plus bas
        z[vide] = z[~vide].min() - 0.3 * min(f["r"] for f in fils)
    return z, num


def _boucle(W, H, sens=1, r=0.18, a=0.235, b=0.74, d=0.22, x0=0.0, **k):
    """Une maille : boucle en oméga de largeur W et de hauteur de rang H. sens 1 : endroit (les jambes en V dessus), -1 : envers."""
    t = np.linspace(0, 2 * np.pi, 60)
    return dict(x=x0 + W * (t / (2 * np.pi) + a * np.sin(2 * t)), y=H * (0.5 + b * np.cos(t)), z=-sens * d * W * np.cos(2 * t), r=r * W, **k)


def _textile(a, h, periode, poil=0.008, c=None, chine=0.05, creux=0.25, rugueux=0.08, taille=None):
    """Finitions communes d'un textile : petites fibres, teinte un peu inégale, sommets un peu plus lisses que les creux."""
    f = a.bruit(max(0.1, 0.15 * periode), max(0.35, 0.7 * periode), 0.5)
    h = a.filtre(h, float(np.clip(0.045 * periode, 0.03, 0.08))) + F(poil) * f  # le duvet arrondit les fils
    b = a.bruit(0.8, 25, 0.8)
    z = (h - h.mean()) / (h.std() + 1e-9)
    t = F(chine) * b + F(0.03) * f + F(0.06) * np.clip(z, -2, 2)
    c = a.couleur((t, 1.0)) if c is None else c + t[..., None]
    return dict(h=h, r=F(rugueux) * (F(0.6) * b - np.clip(z, -2, 2) * F(0.7)), c=c, periode=periode, creux=creux)


# ---------------------------------------------------------------------------------------------------------------------------------- couche A : textiles


@_famille("relief", "tissu", "toile tissée")
def toile(a):
    g = a.lu(0.45, 1.3)
    a.grille(np.clip(g * 60, 32, 64))
    t = _tisser(a, _serge(1, 1), g, g * a.u(0.8, 1.3), lc=a.u(0.8, 1), lt=a.u(0.8, 1), plat=a.u(0.45, 0.8), jeu=a.u(0.04, 0.14), inegal=a.u(0.03, 0.16))
    return _textile(a, t.h, 2 * g, poil=0.01, chine=a.u(0.02, 0.1))


@_famille("relief", "tissu", "sergé")
def serge(a):
    g = a.lu(0.4, 0.95)
    a.grille(np.clip(g * 70, 32, 60))
    t = _tisser(a, _serge(*a.un((2, 1), (3, 1), (2, 2), (4, 2)), sens=a.un(-1, 1)), g, g * a.u(0.9, 1.3), plat=a.u(0.55, 0.9), onde=a.u(0.35, 0.55), jeu=a.u(0.03, 0.1))
    return _textile(a, t.h, 3 * g, chine=a.u(0.02, 0.07))


@_famille("relief", "tissu", "satin tissé")
def satin_tisse(a):
    g = a.lu(0.22, 0.45)
    a.grille(np.clip(g * 130, 32, 50))
    t = _tisser(a, _satin(*a.un((5, 2), (8, 3))), g, g * a.u(1, 1.6), plat=a.u(0.35, 0.6), onde=a.u(0.2, 0.35), jeu=0.08, inegal=0.12, tors=0.03)
    plis = a.bruit(9, 40, 1.0)
    d = _textile(a, t.h + F(a.u(0.05, 0.2)) * plis, g * 5, poil=0.002, chine=0.02, creux=0.1, rugueux=0.05)
    d["r"] = d["r"] - F(0.25) * t.chaine
    return d


@_famille("relief", "tissu", "denim")
def denim(a):
    g = a.lu(0.45, 0.85)
    a.grille(np.clip(g * 75, 36, 60))
    t = _tisser(a, _serge(3, 1, sens=a.un(-1, 1)), g, g * a.u(1.1, 1.5), plat=0.75, onde=0.42, jeu=0.08, inegal=0.15)
    flammes = a.bruit(g, 5 * g, 0.5, fil=12, axe=0)
    bleu = a.un(np.array([-0.55, -0.35, -0.05]), np.array([-0.4, -0.38, -0.3]), np.array([-0.7, -0.55, -0.25]))
    c = a.couleur((t.chaine * (1 + F(0.25) * flammes), bleu), (~t.chaine, -1.3 * bleu + 0.25))
    return _textile(a, t.h + F(0.03) * flammes, 4 * g, poil=0.012, c=c, chine=0.07)


@_famille("relief", "tissu", "chevrons tissés")
def chevron_tisse(a):
    g = a.lu(0.5, 1.0)
    a.grille(np.clip(g * 70, 40, 66))
    t = _tisser(a, _serge(2, 2, pointe=a.un(8, 12)), g, g * a.u(0.9, 1.2), plat=0.8, jeu=0.08, inegal=0.1)
    d = a.ton(a.u(0.1, 0.5), 0.1) * a.un(-1, 1)
    return _textile(a, t.h, 4 * g, poil=0.018, c=a.couleur((t.chaine, d)), chine=0.08)


@_famille("relief", "tissu", "tissu à fils de deux couleurs")
def deux_couleurs(a):
    g = a.lu(0.45, 1.1)
    a.grille(np.clip(g * 72, 38, 70))
    M, k = a.un((_serge(2, 2), 4), (_serge(1, 1), a.un(1, 2, 4, 8)), (_serge(2, 2), 8), (_serge(2, 1), 1), (_serge(1, 1), 0))
    t = _tisser(a, M, g, g * a.u(0.9, 1.15), plat=0.7, jeu=0.07)
    d = a.ton(a.u(0.35, 0.8), a.u(0.05, 0.4))
    if k:  # pied-de-poule, vichy, rayures croisées : les deux nappes alternent de couleur par groupes de k fils
        k2 = max(k, 1)
        m = np.where(t.chaine, (t.j // k2) % 2, (t.i // k2) % 2) if t.nu % (2 * k2) == 0 and t.nv % (2 * k2) == 0 else t.chaine
    else:  # mouliné : la couleur change au hasard le long de chaque fil
        m = np.where(t.chaine, a.bruit(g, 4 * g, 0, fil=3 * g, axe=0) > 0, a.bruit(g, 4 * g, 0, fil=3 * g, axe=1) > 0)
    return _textile(a, t.h, g * 2 * max(k, 2), c=a.couleur((m, d)), chine=0.05)


@_famille("relief", "tissu", "natté")
def natte(a):
    k, g = a.un(2, 3), a.lu(0.35, 0.8)
    a.grille(np.clip(g * 75, 34, 64))
    M = [[(i // k + j // k) % 2 == 0 for j in range(2 * k)] for i in range(2 * k)]
    return _textile(a, _tisser(a, M, g, g * a.u(0.9, 1.2), plat=0.75, onde=0.5, jeu=0.07).h, 2 * k * g, chine=0.05)


@_famille("relief", "tissu", "ripstop")
def ripstop(a):
    g = a.lu(0.22, 0.36)
    a.grille(np.clip(g * 170, 40, 56))
    t = _tisser(a, _serge(1, 1), g, g, plat=0.5, onde=0.35, jeu=0.06)
    nu = a.nb(a.u(4.5, 8))
    X, Y = nu * a.U + F(0.02) * t.w, nu * a.V + F(0.02) * a.frere(t.w)
    e = F(a.u(0.35, 0.6) * nu / a.cote)
    b = np.maximum(_marche(np.abs(X - np.round(X)), e, 0.4 * e), _marche(np.abs(Y - np.round(Y)), e, 0.4 * e))
    gonfle = np.abs(np.sin(np.pi * X) * np.sin(np.pi * Y)) ** F(0.6)
    d = _textile(a, t.h * (1 + b) + F(a.u(0.07, 0.14)) * b + F(a.u(0.05, 0.15)) * gonfle + F(0.05) * a.bruit(6, 25, 1), a.cote / nu, poil=0.002, chine=0.02, creux=0.15)
    d["r"] = d["r"] - F(0.12) * b
    return d


@_famille("relief", "tissu plastique", "cordura")
def cordura(a):
    g = a.lu(0.7, 1.3)
    a.grille(g * 48)
    t = _tisser(a, _serge(1, 1) if a.oui(0.7) else [[(i // 2 + j // 2) % 2 == 0 for j in range(4)] for i in range(4)], g, g * a.u(0.9, 1.1), plat=0.6, jeu=0.13, inegal=0.16, tors=0.05, retors=1)
    f = np.where(t.chaine, a.bruit(0.1, 0.3, 0, fil=1.5, axe=0), a.bruit(0.1, 0.3, 0, fil=1.5, axe=1))
    return _textile(a, t.h + F(0.016) * f, 2 * g, poil=0.008, chine=0.05, rugueux=0.12)


@_famille("relief", "tissu", "nid d'abeille")
def nid_abeille(a):
    P = a.lu(3, 8)
    a.grille(np.clip(P * 9, 40, 72))
    k = a.nb(P)
    g = a.cote / k / 10
    t = _tisser(a, _serge(1, 1), g, g, plat=0.7, jeu=0.05)
    X, Y = k * a.U + F(0.2 * g / P) * t.w, k * a.V + F(0.2 * g / P) * a.frere(t.w)
    x, y = _tri(X), _tri(Y)
    b = np.maximum(1 - x, 1 - y) if a.oui(0.6) else np.abs(x - y) * 0.6 + 0.4 * np.maximum(1 - x, 1 - y)
    return _textile(a, t.h * 0.8 + F(P * a.u(0.12, 0.22)) * np.floor(b * 5 + F(0.5)) / 5 * F(0.4) + F(P * a.u(0.08, 0.14)) * b, P, chine=0.03, creux=0.4)


@_famille("relief", "tissu plastique", "sangle tissée")
def sangle(a):
    g = a.lu(1.1, 2.0)
    a.grille(g * 32)
    t = _tisser(a, _serge(2, 2, pointe=a.un(4, 8)), g, g * a.u(1.1, 1.6), plat=0.55, onde=0.32, jeu=0.04, retors=0, tors=0.0, inegal=0.04)
    f = np.where(t.chaine, a.bruit(0.12, 0.35, 0, fil=5, axe=0), a.bruit(0.12, 0.35, 0, fil=5, axe=1))
    d = _textile(a, t.h + F(0.018) * f, 4 * g, poil=0.004, chine=0.04, creux=0.35)
    d["r"] = d["r"] - F(0.1) * t.chaine
    return d


@_famille("relief", "tissu", "gros-grain")
def gros_grain(a):
    g = a.lu(0.9, 2.2)
    a.grille(np.clip(g * 32, 32, 60))
    t = _tisser(a, _serge(1, 1), a.u(0.25, 0.4), g, plat=1.0, onde=0.25, jeu=0.05, tors=0.0)
    cote = _dome(2 * (t.Y - np.floor(t.Y)) - 1)
    return _textile(a, t.h + F(0.22 * g) * cote, g, poil=0.004, chine=0.03, creux=0.3)


@_famille("relief", "tissu", "galon tressé")
def galon_tresse(a):
    g = a.lu(1.2, 2.8)
    a.grille(np.clip(g * 24, 36, 66))
    t = _tisser(a, _serge(2, 2) if a.oui(0.6) else _serge(1, 1), g, g, lc=0.98, lt=0.98, plat=0.6, onde=0.35, jeu=0.05, tors=0, biais=True)
    m = a.un(3, 4, 5)
    brins = np.where(t.chaine, _tri(m * t.X), _tri(m * t.Y))
    d = _textile(a, t.h + F(0.07 * g / m * 2) * np.sqrt(brins), 2 * g, poil=0.006, chine=0.03, creux=0.35)
    if a.oui(0.35):
        d["c"] += a.couleur((np.where(t.chaine, t.j % 4 == 0, t.i % 4 == 0) & (t.nu % 4 == 0) & (t.nv % 4 == 0), a.ton(a.u(-0.8, 0.8), 0.3)))
    return d


@_famille("relief", "tissu", "jersey, maille endroit")
def jersey(a):
    W = a.lu(0.7, 2.4)
    a.grille(np.clip(W * 34, 34, 70))
    H = W * a.u(0.68, 0.95)
    z, _ = _fils(W, H, [_boucle(W, H, 1, r=a.u(0.155, 0.19), a=a.u(0.2, 0.26), plat=0.8, tors=0.08, tours=7)])
    h, X, Y = a.paver(z, a.nb(W), a.nb(H), jeu=a.u(0.04, 0.12))
    c = a.couleur((a.bruit(W, 4 * W, 0, fil=6 * W, axe=1), 0.1 * a.ton(1, 0.5))) if a.oui(0.4) else None
    return _textile(a, h * F(0.8), W, poil=0.006 + 0.008 * W, c=c, chine=a.u(0.02, 0.08), creux=0.35)


@_famille("relief", "tissu", "maille envers")
def maille_envers(a):
    W = a.lu(0.9, 2.6)
    a.grille(np.clip(W * 30, 36, 70))
    H = W * a.u(0.7, 0.95)
    z, _ = _fils(W, H, [_boucle(W, H, -1, r=a.u(0.16, 0.2), plat=0.85, tors=0.1, tours=7)])
    h, X, Y = a.paver(z, a.nb(W), a.nb(H), jeu=a.u(0.05, 0.12))
    return _textile(a, h * F(0.8), W, poil=0.008 + 0.01 * W, chine=0.05, creux=0.35)


def _cotes(a, k):
    W = a.lu(0.8, 1.8)
    a.grille(np.clip(W * 34, 36, 70))
    H = W * a.u(0.75, 0.95)
    m = [_boucle(W, H, 1 if j < k else -1, r=0.17, x0=j * W, plat=0.8, tors=0.08, tours=6) for j in range(2 * k)]
    z, _ = _fils(2 * k * W, H, m, m=80 * k)
    h, X, Y = a.paver(z, a.nb(2 * k * W), a.nb(H), jeu=0.04 / k)
    x = X - np.floor(X)
    bosse = _marche(np.abs(x - F(0.25)), 0.34, 0.12) if k == 1 else _marche(np.abs(x - F(0.25)), 0.31, 0.16)
    return _textile(a, h * F(0.7) + F(W * a.u(0.5, 0.9)) * bosse, 2 * k * W, poil=0.008 + 0.008 * W, chine=0.04, creux=0.45)


@_famille("relief", "tissu", "côte 1x1")
def cote_1x1(a):
    return _cotes(a, 1)


@_famille("relief", "tissu", "côte 2x2")
def cote_2x2(a):
    return _cotes(a, 2)


@_famille("relief", "tissu", "torsades tricotées")
def torsade(a):
    W = a.lu(1.3, 2.2)
    a.grille(W * 36)
    H = W * 0.85
    z, _ = _fils(W, H, [_boucle(W, H, 1, r=0.175, plat=0.8)])
    L, nu = a.cote / a.nb(9 * W), a.nb(9 * W)
    nv = a.nb(L * a.u(1.1, 1.6))
    Lv = a.cote / nv
    t = np.linspace(0, 2 * np.pi, 80)
    brins = [dict(x=L * (0.5 + 0.17 * np.cos(t + q)), y=Lv * t / (2 * np.pi), z=0.09 * L * np.sin(t + q), r=0.17 * L, plat=0.7) for q in (0, np.pi)]
    g, _ = _fils(L, Lv, brins, m=128, finesse=7)
    g = np.maximum(g, -0.04 * L)
    w = a.bruit(8, 30) * F(0.02)
    X, Y = nu * a.U + w, nv * a.V + a.frere(w)
    gros = a.lire(g, X, Y)
    pli = a.lire(np.gradient(np.pad(g, 1, "wrap"), axis=1)[1:-1, 1:-1].astype(F), X, Y)
    h = a.lire(z, a.nb(W) * a.U + F(2) * np.clip(pli, -0.4, 0.4), a.nb(H) * a.V)
    return _textile(a, gros + h * F(0.6), L, poil=0.02, chine=0.04, creux=0.45)


@_famille("relief", "tissu plastique", "mesh de sport à trous")
def mesh_trous(a):
    P = a.lu(2.2, 6.5)
    a.grille(np.clip(P * 11, 40, 72))
    nu, nv = a.nb(P), a.nb(P * a.u(0.8, 1.3), 2)
    W = a.lu(0.5, 0.8)
    z, _ = _fils(W, W * 0.85, [_boucle(W, W * 0.85, 1, r=0.2, plat=0.7)], m=48)
    h, _, _ = a.paver(z, a.nb(W), a.nb(W * 0.85), jeu=0.05)
    w = a.bruit(P, 5 * P) * F(0.03)
    X, Y = nu * a.U + w, nv * a.V + a.frere(w)
    i = np.floor(Y)
    x = X + F(0.5) * (i % 2)
    x, y = 2 * (x - np.floor(x)) - 1, 2 * (Y - i) - 1
    al, p = a.u(0.38, 0.66), a.un(2, 2, 3)
    d = (np.abs(x / F(al)) ** p + np.abs(y / F(al * a.u(0.9, 1.35))) ** p) ** F(1 / p)
    t = _marche(d, 0.75, 1.12)
    bord = np.exp(-(((d - F(1.35)) / F(0.35)) ** 2))
    prof = a.u(0.3, 0.6)
    fond = F(0.05) * a.bruit(0.3, 0.8)
    h = t * (h + F(0.12 * P * 0.6) * bord) + (1 - t) * (F(-prof) + fond)
    out = _textile(a, h, a.cote / nu, poil=0.006, chine=0.03, creux=0.5)
    out["c"] += a.couleur((1 - t, a.ton(a.u(-1.0, -0.3), 0.15)))
    return out


@_famille("relief", "tissu plastique", "mesh losange")
def mesh_losange(a):
    P = a.lu(1.8, 5)
    a.grille(np.clip(P * 13, 38, 66))
    nu, nv = a.nb(P), a.nb(P * a.u(1.1, 1.9))
    w = a.bruit(P, 5 * P) * F(0.025)
    X, Y = nu * a.U + w, nv * a.V + a.frere(w)
    p, q = X + Y, X - Y
    k = a.un(2, 3)
    e = a.u(0.3, 0.42)
    b1, b2 = (2 * np.abs(v - np.round(v)) / F(e * 2) for v in (p, q))
    f1, f2 = (_dome(b) * (1 + F(0.14) * np.sin(TAU * (k * 4 * v + 1.5 * b))) for b, v in ((b1, q), (b2, p)))
    h = np.maximum(f1 + F(0.25) * np.cos(np.pi * (q - p)) * (f1 > 0), f2)
    trou = _marche(np.maximum(f1, f2), 0.45, 0.05)
    d = _textile(a, F(0.16 * P) * h - F(0.2) * trou, a.cote / nu, poil=0.008, chine=0.03, creux=0.45)
    d["c"] += a.couleur((trou, a.ton(a.u(-0.9, -0.3), 0.15)))
    return d


@_famille("relief", "tissu", "maille jacquard (chaussure)")
def knit_jacquard(a):
    W = a.lu(0.7, 1.5)
    a.grille(np.clip(W * 48, 42, 72))
    H = W * a.u(0.7, 0.95)
    z, _ = _fils(W, H, [_boucle(W, H, 1, r=0.17, plat=0.8, tors=0.06, tours=6)], m=64)
    nu, nv = a.nb(W), a.nb(H)
    h, X, Y = a.paver(z, nu, nv, jeu=0.04)
    j, i = np.floor(X).astype(int) % nu, np.floor(Y).astype(int) % nv
    x, y = (np.arange(nu) + 0.5) / nu, (np.arange(nv) + 0.5) / nv
    kx, ky = a.rng.integers(2, 7), a.rng.integers(2, 7)
    genre = a.un("zigzag", "ondes", "points", "chine")
    if genre == "zigzag":
        m = np.sin(2 * np.pi * (ky * y[:, None] + a.u(0.15, 0.4) * _tri(kx * x)[None]) * 2) > a.u(-0.3, 0.4)
    elif genre == "ondes":
        m = np.sin(2 * np.pi * (kx * x[None] + 0.25 * np.sin(2 * np.pi * ky * y[:, None]))) > a.u(-0.5, 0.5)
    elif genre == "points":
        m = np.cos(2 * np.pi * kx * 2 * x)[None] * np.cos(2 * np.pi * ky * 2 * y)[:, None] > a.u(0.1, 0.5)
    else:
        m = a.rng.random((nv, nu)) > a.u(0.4, 0.8)
    m = np.broadcast_to(m, (nv, nu))
    M = m[i, j]
    ajour = a.oui(0.5)  # certaines mailles sont ouvertes ou en relief, comme sur les tiges tricotées
    h = h * F(0.8) * (1 + F(0.3) * M) + F(W * a.u(0.2, 0.5)) * M * (1 if ajour else 0.3)
    return _textile(a, h, a.cote / (2 * ky), poil=0.01, c=a.couleur((M, a.ton(a.u(-0.7, 0.7), a.u(0, 0.4)))), chine=0.03, creux=0.4)


@_famille("relief", "tissu", "maille chaîne")
def maille_chaine(a):
    W = a.lu(0.9, 2.0)
    a.grille(np.clip(W * 34, 36, 64))
    H = W * a.u(0.9, 1.4)
    t = np.linspace(0, 1, 30)
    f = [dict(x=W * (0.5 + s * (0.05 + 0.2 * np.sin(np.pi * t))), y=H * (1.35 * t - 0.1), z=0.25 * W * np.sin(np.pi * t * 0.9 + 0.1), r=0.15 * W, tors=0.08, tours=4) for s in (-1, 1)]
    f += [dict(x=W * (0.5 + t), y=H * (0.15 + 0.5 * t), z=-0.12 * W + 0 * t, r=0.13 * W, tors=0.08, tours=3)]
    z, _ = _fils(W, H, f)
    h, X, Y = a.paver(np.maximum(z, -0.3 * W), a.nb(W), a.nb(H), jeu=0.06)
    return _textile(a, h * F(0.8), W, poil=0.012, chine=0.04, creux=0.4)


@_famille("relief", "tissu plastique", "résille")
def resille(a):
    P = a.lu(2.5, 7)
    a.grille(np.clip(P * 10, 40, 72))
    W, H = P, P * a.u(1, 1.7)
    r = P * a.u(0.07, 0.12)
    s = np.linspace(0, 1, 50)
    e = _marche(s.astype(F), 0.12, 0.38) - _marche(s.astype(F), 0.62, 0.88)
    f = [dict(x=W * (0.5 * e * 0.98 * q + (0.25 if q > 0 else 0.75) - 0.25 * q), y=H * s, z=0.4 * r * np.sin(4 * np.pi * s) * q, r=r, tors=0.12, tours=8) for q in (1, -1)]
    z, _ = _fils(W, H, f, m=128)
    fond = -a.u(0.25, 0.5)
    h, X, Y = a.paver(np.maximum(z, fond), a.nb(W), a.nb(H), jeu=0.035)
    trou = _marche(h, fond * 0.5, fond * 0.8)
    d = _textile(a, h, P, poil=0.006, chine=0.03, creux=0.5)
    d["c"] += a.couleur((trou, a.ton(a.u(-1.0, -0.4), 0.1)))
    return d


def _pile(a, fin=(0.12, 0.4), zones=(6, 30), force=0.22):
    """Poil couché par zones : fibres fines, teinte et brillance qui suivent le sens du poil."""
    f = a.bruit(*fin, 0.3)
    sens = np.tanh(1.3 * a.bruit(*zones, 1.2))
    return f, sens * F(force)


@_famille("relief", "tissu", "velours côtelé")
def velours_cotele(a):
    P = a.lu(1.6, 5.5)
    a.grille(np.clip(P * 14, 40, 72))
    k = a.nb(P)
    w = a.bruit(8, 40, 0.5) * F(0.025)
    x = _tri(k * a.U + w)
    f, sens = _pile(a, (0.12, 0.45), force=0.12)
    h = F(P * a.u(0.14, 0.24)) * x ** F(a.u(0.35, 0.6)) + F(0.025) * f * (F(0.3) + x) + F(0.03) * a.bruit(0.5, 2, 0, fil=0.5, axe=1) * x
    vallee = _marche(x, 0.35, 0.05)
    return dict(h=h, r=F(0.1) * vallee + sens, c=a.couleur((F(0.8) * sens + F(0.05) * f - F(0.35) * vallee, 1.0)), periode=a.cote / k, creux=0.45)


@_famille("relief", "tissu", "velours")
def velours(a):
    a.grille(a.u(50, 80))
    f, sens = _pile(a, (0.15, 0.5), (8, 40), a.u(0.18, 0.35))
    g = a.bruit(0.5, 2.5, 0.5)
    ecrase = a.bruit(3, 14, 1)
    h = a.pente(f + F(0.8) * g, a.u(0.18, 0.32)) + F(0.06) * ecrase
    return dict(h=h, r=F(0.6) * sens, c=a.couleur((sens + F(0.06) * f + F(0.05) * g, 1.0)), periode=0.4, creux=0.2)


@_famille("relief", "tissu", "feutre")
def feutre(a):
    a.grille(a.u(44, 64))
    nb = int(a.u(0.4, 0.8) * a.cote**2)
    x, y = a.points(nb)
    f = a.lignes(a.traits(x, y, a.rng.uniform(0, 6.3, nb), a.rng.uniform(2, 7, nb), a.rng.normal(0, 0.35, nb), 0.4, serre=1.6), 0.07)
    m = a.bruit(0.8, 6, 0.7)
    h = a.pente(np.tanh(f * F(0.7)) + F(0.6) * m + F(0.25) * a.bruit(0.15, 0.5), a.u(0.2, 0.34))
    c = a.couleur((F(0.05) * m + F(0.09) * np.tanh(f), a.ton(1, 0.4)))
    if a.oui(0.4):  # feutre chiné : une part des fibres est d'une autre teinte
        k = nb // 3
        g = a.lignes(a.traits(*a.points(k), a.rng.uniform(0, 6.3, k), a.rng.uniform(2, 7, k), a.rng.normal(0, 0.35, k), 0.4, serre=1.6), 0.08)
        c += a.couleur((np.tanh(g), a.ton(a.u(-0.5, 0.5), 0.2)))
    return dict(h=h, r=F(0.05) * m, c=c, periode=1.5, creux=0.2)


def _bouclettes(a, P, dens, arc, haut, r, jeu=0.02):
    """Lit de fils courbes jetés au hasard. arc(x, y, q, s) rend les points d'une bouclette. La cellule, plusieurs fois P, se répète 3 ou 4 fois."""
    k = a.un(3, 4)
    L = a.cote / k
    m, s, f = max(5, round(dens * L / P)), np.linspace(0, 1, 13), []
    for i in range(m * m):
        x, y = ((np.array([i % m, i // m]) + 0.5 + a.rng.normal(0, 0.28, 2)) * L / m)
        X, Y = arc(x, y, a.rng.uniform(0, 2 * np.pi), s)
        f.append(dict(x=X, y=Y, z=P * a.rng.uniform(*haut) * np.sin(np.pi * s), r=r * P))
    z, _ = _fils(L, L, f, m=200 if k == 4 else 260, finesse=1.8)
    return a.paver(np.maximum(z, 0), k, k, jeu=jeu, long=0.8)[0]


@_famille("relief", "tissu", "polaire bouclée")
def polaire(a):
    P = a.lu(1.0, 2.2)
    a.grille(np.clip(P * 36, 44, 76))

    def frisure(x, y, q, s):
        R, t = P * a.rng.uniform(0.25, 0.42), q + a.rng.choice([-1, 1]) * s * a.rng.uniform(4, 6.5)
        return x + R * np.cos(t), y + R * np.sin(t)
    h = _bouclettes(a, P, a.u(1.25, 1.6), frisure, (0.15, 0.55), 0.15)
    amas = a.bruit(1.6 * P, 6 * P, 0.6)
    d = _textile(a, h * F(0.8) + F(0.14 * P) * amas, P, poil=0.015, chine=0.04, creux=0.4)
    d["c"] += a.couleur((np.clip(amas, -2, 2), 0.06))
    return d


@_famille("relief", "tissu", "éponge bouclette")
def eponge(a):
    P = a.lu(0.9, 1.8)
    a.grille(np.clip(P * 40, 40, 66))

    def boucle(x, y, q, s):
        l, b = P * a.rng.uniform(0.3, 0.5) * (2 * s - 1), P * a.rng.normal(0, 0.35) * np.sin(np.pi * s)
        return x + l * np.cos(q) - b * np.sin(q), y + l * np.sin(q) + b * np.cos(q)
    return _textile(a, _bouclettes(a, P, 1.5, boucle, (0.35, 0.65), 0.2), P, poil=0.012, chine=0.04, creux=0.45)


@_famille("relief", "tissu", "bouillonné (seersucker, fronces)")
def bouillonne(a):
    P = a.lu(5, 11)
    a.grille(np.clip(P * 7, 46, 78))
    k = a.nb(P)
    x = k * a.U + F(0.05) * a.bruit(8, 40)
    env = _marche(_tri(x), 0.25, 0.7) if a.oui(0.6) else F(1)
    f = a.bruit(P * 0.22, P * 0.6, 0.3, fil=P * 0.55, axe=1)
    g = a.lu(0.35, 0.5)
    t = _tisser(a, _serge(1, 1), g, g, plat=0.6, jeu=0.1)
    d = _textile(a, F(P * a.u(0.045, 0.08)) * f * env + t.h * F(0.8), P, poil=0.004, chine=0.02, creux=0.25)
    if a.oui(0.5):
        d["c"] += a.couleur((_marche(_tri(x), 0.45, 0.55), a.ton(a.u(-0.5, 0.5), 0.3)))
    return d


@_famille("relief", "tissu", "matelassé piqué")
def matelasse(a):
    P = a.lu(12, 26)
    a.grille(np.clip(P * 4, 60, 100))
    k = a.nb(P)
    losange = a.oui(0.65)
    X, Y = (k * (a.U + a.V), k * (a.U - a.V)) if losange else (k * a.U, k * a.V)
    w = a.bruit(6, 30) * F(0.012)
    X, Y = X + w, Y + a.frere(w)
    x, y = np.sin(np.pi * X), np.sin(np.pi * Y)
    p = a.cote / k / (np.sqrt(2) if losange else 1)
    b = np.abs(x * y) ** F(0.45)
    dx, dy = np.abs(X - np.round(X)) * F(p), np.abs(Y - np.round(Y)) * F(p)
    sp = max(1, round(p / a.u(2, 3)))
    fil = np.maximum(_dome(dx / F(0.35)) * _marche(_tri(sp * Y), 0.2, 0.5), _dome(dy / F(0.35)) * _marche(_tri(sp * X), 0.2, 0.5))
    fronce = a.bruit(1.2, 5, 0.5) * np.exp(-np.minimum(dx, dy) / F(0.14 * p))
    g = 0.4
    t = _tisser(a, _serge(1, 1), g, g, plat=0.45, jeu=0.05)
    d = _textile(a, F(p * a.u(0.09, 0.16)) * b + F(0.35) * fil + F(0.012 * p) * fronce + t.h * F(0.6), p, poil=0.002, chine=0.02, creux=0.4)
    return d


@_famille("relief", "tissu", "broderie au passé plat")
def broderie(a):
    P = a.lu(6, 14)
    a.grille(np.clip(P * 6, 44, 80))
    w = a.cellules(P, gigue=0.9, onde=a.bruit(P, 4 * P), ond=0.12)
    q = a.rng.uniform(0, np.pi, w.nb).astype(F)[w.num]
    ca, sa = np.cos(q), np.sin(q)
    x, y = w.dx * F(w.pu), w.dy * F(w.pv)
    tr, lo = -x * sa + y * ca, x * ca + y * sa
    g = a.u(0.35, 0.55)
    z = tr / F(g) + F(0.08) * a.bruit(1, 5)
    brin = _dome(2 * (z - np.floor(z)) - 1)
    L = a.u(3, 6)
    pas = lo / F(L) + F(0.37) * np.floor(z)
    pique = _marche(np.abs(pas - np.round(pas)) * F(L), 0.35, 0.05)
    bord = _marche(w.f2 - w.f1, 0.0, 1.0 / P)
    c = a.couleur((a.rng.normal(0, 1, w.nb).clip(-1.5, 1.5).astype(F)[w.num], 0.15 * a.ton(1, a.u(0, 0.8))))
    d = _textile(a, F(0.45 * g) * brin * (1 - F(0.6) * pique) + F(a.u(0.25, 0.5)) * np.sqrt(bord), P, poil=0.003, c=c, chine=0.02, creux=0.35)
    d["r"] = d["r"] - F(0.1) * brin
    return d


@_famille("relief", "tissu cuir", "rangs de points de couture")
def point_couture(a):
    e = a.lu(12, 26)
    a.grille(np.clip(e * 3, 48, 80))
    nu, L = a.nb(e), a.u(1.8, 3.3)
    nv = a.nb(L)
    W, H, r = a.cote / nu, a.cote / nv, a.u(0.2, 0.38)
    rangs = [0.5 * W] if a.oui(0.35) else [0.5 * W - a.u(1, 1.6), 0.5 * W + a.u(1, 1.6)]
    s = np.linspace(0, 1, 24)
    f = [dict(x=x + 0.06 * L * (2 * s - 1), y=H * (0.06 + 0.88 * s), z=r * (2.2 * np.sin(np.pi * s) ** 0.6 - 1.4), r=r, tors=0.16, tours=4) for x in rangs]
    z, _ = _fils(W, H, f, m=int(np.clip(W / H * 48, 128, 360)))
    w = a.bruit(8, 40) * F(0.15 / W)
    X, Y = nu * a.U + w, nv * a.V
    fil = a.lire(np.maximum(z, -2 * r), X, Y)
    x = (X - np.floor(X)) * F(W)
    sillon = sum(np.exp(-(((x - F(q)) / F(0.9)) ** 2)) for q in rangs)
    fronce = a.bruit(0.8, 3, 0, fil=1.5, axe=1) * sillon
    fond = F(-a.u(0.15, 0.3)) * sillon + F(0.05) * fronce
    if a.oui():
        o = _tisser(a, _serge(1, 1), 0.45, 0.45, plat=0.5)
        fond = fond + o.h * F(0.7)
    else:
        fond = fond + _grain(a, a.u(0.8, 1.6), 0.12)
    m = _marche(fil - fond, 0.0, 0.05)
    c = a.couleur((m, a.ton(a.u(-0.7, 0.7), 0.2) if a.oui(0.6) else np.zeros(3)))
    return dict(h=np.where(m > 0.5, np.maximum(fil, fond), fond), r=F(-0.1) * m + F(0.04) * a.bruit(1, 10), c=c, periode=H, creux=0.35)


@_famille("relief", "metal plastique tissu", "treillis")
def treillis(a):
    P = a.lu(1.0, 4)
    a.grille(np.clip(P * 20, 36, 66))
    l = a.u(0.35, 0.6)
    t = _tisser(a, _serge(1, 1) if a.oui(0.7) else _serge(2, 2), P, P, lc=l, lt=l, plat=0.95, onde=0.45, jeu=0.02, tors=0, inegal=0.02)
    h = np.maximum(t.h, F(-1.3 * t.ep))
    v = t.vide.astype(F)
    f = a.bruit(0.15, 0.6)
    return dict(h=h + F(0.003) * f, r=F(0.25) * v + F(0.05) * f, c=a.couleur((v, a.u(-1.0, -0.3)), (f, 0.02)), s=F(-a.u(0.6, 1.4)) * v, periode=P, creux=0.5)


@_famille("relief", "tissu", "corde")
def corde(a):
    D = a.lu(3.5, 10)
    a.grille(np.clip(D * 8, 40, 76))
    k = a.nb(D)
    D = a.cote / k
    x = k * a.U + F(0.02) * a.bruit(8, 40)
    x = 2 * (x - np.floor(x)) - 1
    q = np.arcsin(np.clip(x, -1, 1)) / F(np.pi)
    nv = a.nb(D * a.u(0.4, 0.7))
    t = nv * a.V + F(a.u(0.7, 1.1)) * q * 2
    y = 2 * (t - np.floor(t)) - 1
    m = a.un(3, 4, 6)
    s = np.sin(TAU * (m * t - 2 * m * y * F(0.3) + F(2) * q))
    toron = _dome(y * F(0.97))
    h = F(D / 2 * 0.75) * _dome(x * F(0.99)) + F(D * 0.16) * toron * _dome(x) + F(D * 0.02) * s * toron
    f = a.bruit(0.12, 0.4)
    return dict(h=h + F(0.02) * f, r=F(0.05) * f, c=a.couleur((F(0.25) * toron + F(0.05) * a.bruit(0.4, 6, 0.5) + F(0.04) * s, 1.0)), periode=a.cote / nv, creux=0.5)


@_famille("relief", "bois papier plastique", "vannerie, osier")
def vannerie(a):
    P = a.lu(3, 7.5)
    a.grille(np.clip(P * 14, 44, 90))
    t = _tisser(a, a.un(_serge(1, 1), _serge(1, 1), _serge(2, 1), _serge(2, 2)), P * a.u(1, 2.2), P, lc=a.u(0.7, 0.95), lt=0.95, plat=a.u(0.3, 0.65), onde=0.42, jeu=0.05, tors=0, inegal=0.12, biais=a.oui(0.25))
    f = np.where(t.chaine, a.bruit(0.12, 0.8, 0.4, fil=8, axe=0), a.bruit(0.12, 0.8, 0.4, fil=8, axe=1))
    h = np.maximum(t.h, F(-1.4 * t.ep)) + F(0.02) * f
    b = np.where(t.chaine, a.rng.normal(0, 1, t.nu).astype(F)[t.j], a.rng.normal(0, 1, t.nv).astype(F)[t.i])
    v = t.vide.astype(F)
    return dict(h=h, r=F(0.08) * f + F(0.06) * b, c=a.couleur((np.clip(b, -2, 2), 0.12 * a.ton(1, 0.4)), (f, 0.07 * a.ton(1, 0.3)), (v, -1.0)), periode=P, creux=0.45)


# ------------------------------------------------------------------------------------------------------------------------------------- couche A : cuirs


def _grain(a, P, pente, plis=0.4, gigue=1.0):
    """Grain de cuir : galets inégaux séparés par des sillons, quelques sillons plus longs."""
    o = a.onde(P)
    w = a.cellules(P, gigue=gigue, onde=o, ond=0.14)
    b = _marche(w.f2 - w.f1, 0.0, 0.42)
    h = np.sqrt(b) * (1 + F(0.25) * o) - F(plis) * np.exp(-((a.bruit(2.5 * P, 9 * P) / F(0.12)) ** 2)) * (1 - b * F(0.5))
    return a.pente(h, pente).astype(F)


@_famille("relief", "cuir plastique", "cuir lisse")
def cuir_lisse(a):
    a.grille(a.u(40, 60))
    pores = a.lignes((*a.points(int(a.u(1.0, 2.5) * a.cote**2))[:, :, None], F(0.09)), 0.09)
    h = a.pente(_grain(a, a.u(0.6, 1.1), 1.0, gigue=1) + 0, a.u(0.035, 0.075)) - F(0.004) * np.tanh(pores) + F(a.u(0.01, 0.03)) * a.bruit(5, 30, 1)
    b = a.bruit(1, 20, 0.7)
    return dict(h=h, r=F(0.07) * b, c=a.couleur((b, 0.03)), periode=0.9, creux=0.1)


def _cuir(a, P, pente, creux=0.3, fin=True):
    h = _grain(a, P, pente, plis=a.u(0.2, 0.6))
    z = (h - h.mean()) / h.std()
    if fin:
        h = h + a.pente(a.bruit(0.15, 0.5, 0.3), a.u(0.03, 0.07))
    b = a.bruit(3, 30, 1)
    f = np.clip(z, -2.5, 1)
    return dict(h=h, r=F(-0.09) * f + F(0.05) * b, c=a.couleur((f, 0.07), (b, 0.03)), periode=P, creux=creux)


@_famille("relief", "cuir plastique", "cuir à grain fin")
def cuir_grain_fin(a):
    P = a.lu(0.8, 1.7)
    a.grille(np.clip(P * 42, 38, 64))
    return _cuir(a, P, a.u(0.14, 0.26), 0.2)


@_famille("relief", "cuir plastique", "cuir à gros grain")
def cuir_grain_gros(a):
    P = a.lu(2.2, 5)
    a.grille(np.clip(P * 20, 46, 88))
    return _cuir(a, P, a.u(0.18, 0.34), 0.3)


@_famille("relief", "cuir", "cuir craquelé")
def cuir_craquele(a):
    P = a.lu(2.5, 7)
    a.grille(np.clip(P * 14, 46, 84))
    o = a.onde(P)
    w, v = a.cellules(P, P * a.u(0.5, 1), gigue=1, onde=o, ond=0.13), a.cellules(P * 0.36, gigue=1, onde=o, ond=0.13)
    q = _marche(a.bruit(6, 30, 1), -0.9, 0.7)
    fe = np.exp(-(((w.f2 - w.f1) / F(0.07)) ** 2)) * (F(0.35) + F(0.65) * q)
    ff = np.exp(-(((v.f2 - v.f1) / F(0.09)) ** 2)) * _marche(q, 0.6, 1.0)
    f = np.maximum(fe, F(0.4) * ff)
    h = F(-0.022 * P) * f + F(0.012 * P) * _marche(w.f2 - w.f1, 0.5, 0.0) * q + a.pente(np.abs(a.bruit(0.4, 1.4, 0.3)), 0.06)
    return dict(h=h, r=F(0.3) * f + F(0.05) * o, c=a.couleur((f, a.ton(a.u(-0.7, -0.2), 0.12) if a.oui(0.7) else a.ton(a.u(0.2, 0.5), 0.1))), periode=P, creux=0.4)


@_famille("relief", "cuir plastique", "cuir crocodile")
def crocodile(a):
    P = a.lu(7, 15)
    a.grille(np.clip(P * 8, 64, 104))
    w = a.cellules(P * a.u(1, 1.5), P, gigue=0.32, onde=a.onde(P), ond=0.05, decal=a.un(0.0, 0.5))
    d = w.f2 - w.f1
    pli = a.bruit(0.5, 2.0, 0.3, fil=2.5, axe=a.un(0, 1))
    b = _marche(d, 0.02, a.u(0.14, 0.26))
    h = F(P * a.u(0.045, 0.075)) * np.sqrt(b) * (1 - F(0.8) * w.f1 * w.f1) + F(0.012) * pli * (F(0.3) + 1 - b) + _grain(a, 0.8, 0.04)
    return dict(h=h, r=F(0.35) * (1 - b) + F(0.03) * pli, c=a.couleur((1 - b, a.ton(-0.4, 0.1)), (a.rng.normal(0, 1, w.nb).clip(-2, 2).astype(F)[w.num], 0.05)), periode=P, creux=0.4)


def _brosse_poil(a, pente, zones, force):
    """Surface à poil ras : fibres très courtes, plaques claires et sombres selon le sens où la main l'a brossée."""
    w = np.tanh(1.5 * a.bruit(*zones, 0.9)) * F(0.7) + F(0.3) * a.bruit(2, 9, 0.5, fil=14, axe=a.un(0, 1))
    f = a.bruit(0.14, 0.5, 0.2)
    h = a.pente(f + F(0.5) * a.bruit(0.4, 1.6, 0.4), pente) + F(0.02) * w
    return dict(h=h, r=F(0.3 * force) * w, c=a.couleur((F(force) * w + F(0.035) * f, 1.0)), periode=0.5, creux=0.15)


@_famille("relief", "cuir tissu", "daim")
def daim(a):
    a.grille(a.u(48, 80))
    return _brosse_poil(a, a.u(0.16, 0.3), (7, 40), a.u(0.1, 0.22))


@_famille("relief", "cuir", "nubuck")
def nubuck(a):
    a.grille(a.u(48, 80))
    d = _brosse_poil(a, a.u(0.07, 0.13), (14, 60), a.u(0.05, 0.12))
    d["h"] = d["h"] + _grain(a, 1.4, 0.05)
    return d


@_famille("relief", "cuir plastique caoutchouc", "cuir perforé")
def cuir_perfore(a):
    P = a.lu(2.6, 6.5)
    a.grille(np.clip(P * 12, 40, 72))
    quinconce = a.oui()
    nu, nv = a.nb(P), a.nb(P * (0.866 if quinconce else 1), 2)
    X, Y = nu * a.U, nv * a.V
    i = np.floor(Y)
    x = X + F(0.5 * quinconce) * (i % 2)
    d = np.hypot((x - np.floor(x) - F(0.5)) * F(a.cote / nu), (Y - i - F(0.5)) * F(a.cote / nv))
    R = P * a.u(0.13, 0.22)
    t = _marche(d, 0.8 * R, 1.15 * R)
    base = _grain(a, a.u(0.8, 1.6), a.u(0.05, 0.16))
    bord = F(-0.07 * R) * np.exp(-(((d - F(1.3 * R)) / F(0.35 * R)) ** 2))
    b = a.bruit(2, 30, 1)
    return dict(h=(base + bord) * t - F(R * a.u(0.5, 0.8)) * (1 - t), r=F(0.35) * (1 - t) + F(0.05) * b, c=a.couleur((1 - t, a.ton(a.u(-1.6, -0.8), 0.1)), (b, 0.03)), periode=P, creux=0.5)


@_famille("relief", "cuir plastique", "simili cuir (grain embossé)")
def simili(a):
    a.grille(a.u(44, 72))
    P = a.lu(0.9, 2.2)
    o = a.bruit(0.45 * P, 1.4 * P, 0.2)  # grain vermiculé d'un rouleau, plus régulier qu'un vrai cuir
    b = _marche(np.abs(o), 0.08, 0.7) if a.oui() else _marche(o, -0.5, 0.3)
    h = a.pente(b, a.u(0.1, 0.22))
    z = b - b.mean()
    return dict(h=h, r=F(-0.15) * z + F(0.03) * a.bruit(2, 20, 1), c=a.couleur((z, 0.05)), periode=P, creux=0.2)


# --------------------------------------------------------------------------------------------------------------- couche A : caoutchouc, mousses, plastiques


def _moule(a, h, pente=0.03, grain=(0.2, 0.8)):
    """Finition d'une pièce moulée : grain fin, brillance un peu inégale."""
    f, b = a.bruit(*grain, 0.3), a.bruit(2, 30, 1)
    return dict(h=h + a.pente(f, pente), r=F(0.05) * b + F(0.03) * f, c=a.couleur((b, 0.025)))


@_famille("relief", "caoutchouc plastique", "caoutchouc à picots")
def picots_caoutchouc(a):
    P = a.lu(1.8, 5)
    a.grille(np.clip(P * 16, 38, 72))
    nu, nv = a.nb(P), a.nb(P * 0.866, 2)
    Y = nv * a.V
    i = np.floor(Y)
    x = nu * a.U + F(0.5) * (i % 2)
    d = np.hypot((x - np.floor(x) - F(0.5)) * F(a.cote / nu), (Y - i - F(0.5)) * F(a.cote / nv)) / F(P)
    R = a.u(0.26, 0.4)
    b = _marche(d, R, R * a.u(0.45, 0.8)) if a.oui() else _dome(d / F(R))
    return _moule(a, F(P * a.u(0.13, 0.24)) * b, a.u(0.03, 0.09)) | dict(periode=P, creux=0.35)


@_famille("relief", "caoutchouc", "caoutchouc à chevrons")
def chevrons_caoutchouc(a):
    P = a.lu(2.2, 6.5)
    a.grille(np.clip(P * 13, 42, 78))
    nv, nu = a.nb(P), a.nb(P * a.u(1.6, 3.5))
    z = _tri(nu * a.U) * F(a.u(0.6, 1.1) * a.cote / nu / 2 / (a.cote / nv)) + nv * a.V
    e = a.u(0.3, 0.5)
    b = _marche(_tri(z), e, e + a.u(0.15, 0.35))
    return _moule(a, F(P * a.u(0.12, 0.22)) * b, a.u(0.03, 0.09)) | dict(periode=P, creux=0.4)


@_famille("relief", "caoutchouc plastique", "stries moulées")
def strie(a):
    P = a.lu(1.2, 4.5)
    a.grille(np.clip(P * 18, 36, 70))
    k = a.nb(P)
    x = _tri(k * a.U)
    b = a.un(_marche(x, 0.25, 0.6), np.sqrt(x), F(0.5) - F(0.5) * np.cos(np.pi * x))
    return _moule(a, F(P * a.u(0.12, 0.22)) * b, a.u(0.02, 0.07)) | dict(periode=P, creux=0.35)


@_famille("relief", "caoutchouc plastique", "gaufre moulée")
def gaufre(a):
    P = a.lu(3.5, 9)
    a.grille(np.clip(P * 10, 44, 86))
    k = a.nb(P)
    X, Y = (k * (a.U + a.V), k * (a.U - a.V)) if a.oui(0.4) else (k * a.U, k * a.V)
    e, l = a.u(0.2, 0.45), a.u(0.12, 0.3)
    b = np.minimum(_marche(_tri(X), e, e + l), _marche(_tri(Y), e, e + l))
    return _moule(a, F(P * a.u(0.1, 0.2)) * (b if a.oui(0.7) else 1 - b), a.u(0.03, 0.08)) | dict(periode=P, creux=0.4)


@_famille("relief", "mousse", "mousse EVA")
def mousse_eva(a):
    a.grille(a.u(40, 66))
    P = a.lu(0.4, 1.1)
    w = a.cellules(P, gigue=1, onde=a.bruit(P, 4 * P), ond=0.2)
    h = a.pente(_marche(w.f1, 0.1, 0.8) * F(-1) + F(0.5) * a.bruit(0.2, 0.8), a.u(0.14, 0.28)) + F(0.02) * a.bruit(3, 14, 1)
    b = a.bruit(1, 20, 1)
    return dict(h=h, r=F(0.05) * b, c=a.couleur((b, 0.03)), periode=P, creux=0.2)


@_famille("relief", "mousse", "mousse à cellules ouvertes")
def mousse_cellules(a):
    P = a.lu(0.7, 2.2)
    a.grille(np.clip(P * 34, 40, 66))
    w = a.cellules(P, gigue=1, onde=a.bruit(P, 3 * P), ond=0.15)
    v = a.cellules(P * 0.5, gigue=1)
    t = np.clip(1 - (w.f1 / F(0.62)) ** 2, 0, 1) ** F(0.6)  # bulles ouvertes, en cuvettes
    prof = a.rng.uniform(0.35, 1.3, w.nb).astype(F)[w.num]
    h = F(-0.32 * P) * t * prof - F(0.06 * P) * _marche(v.f2 - v.f1, 0.1, 0.5)
    return dict(h=h, r=F(0.1) * t, c=a.couleur((t * prof, -0.35), (a.bruit(2, 20, 1), 0.03)), periode=P, creux=0.5)


@_famille("relief", "bois", "liège")
def liege(a):
    P = a.lu(1.8, 4.5)
    a.grille(np.clip(P * 20, 44, 76))
    o = a.onde(P)
    w = a.cellules(P, gigue=1, onde=o, ond=0.14)
    g = a.rng.normal(0, 1, w.nb).clip(-2, 2).astype(F)[w.num]
    j = np.exp(-(((w.f2 - w.f1) / F(0.1)) ** 2))
    trous = _marche(a.bruit(0.8, 7, 0.9), 1.7, 2.1)
    f = a.bruit(0.2, 0.7)
    return dict(h=F(0.03) * g - F(0.05) * j - F(0.25) * trous + F(0.014) * f, r=F(0.08) * j + F(0.05) * g,
                c=a.couleur((g, (0.09, 0.12, 0.15)), (j, (-0.25, -0.3, -0.35)), (trous, (-0.9, -1.1, -1.3)), (f, 0.05)), periode=P, creux=0.35)


@_famille("relief", "plastique caoutchouc", "plastique grainé (VDI)")
def plastique_vdi(a):
    a.grille(a.u(36, 56))
    P = a.lu(0.35, 0.9)
    f = a.bruit(0.45 * P, 2.2 * P, 0.4)
    h = a.pente(np.tanh(f) if a.oui() else f, a.u(0.1, 0.24))
    b = a.bruit(3, 30, 1)
    return dict(h=h, r=F(0.05) * b - F(0.03) * f, c=a.couleur((b, 0.015)), periode=P, creux=0.12)


@_famille("relief", "plastique", "plastique moulé lisse")
def plastique_lisse(a):
    a.grille(a.u(70, 110))
    h = a.pente(a.bruit(7, 40, 0.7), a.u(0.006, 0.018))
    b = a.bruit(3, 40, 1, fil=a.u(10, 30), axe=a.un(0, 1))  # lignes d'écoulement
    return dict(h=h + a.pente(a.bruit(0.4, 1.2), 0.004), r=F(0.06) * b, c=a.couleur((b, 0.012)), periode=15, creux=0)


@_famille("relief", "plastique caoutchouc", "revêtement soft-touch")
def soft_touch(a):
    a.grille(a.u(50, 80))
    h = a.pente(a.bruit(0.25, 0.7), a.u(0.02, 0.04)) + a.pente(a.bruit(6, 30, 1), 0.006)
    b = a.bruit(2, 25, 0.8)
    return dict(h=h, r=F(0.08) * b, c=a.couleur((b, 0.03)), periode=0.4, creux=0)


@_famille("relief", "plastique", "impression 3D (couches)")
def impression_3d(a):
    P = a.lu(0.2, 0.65)
    a.grille(np.clip(P * 130, 34, 70))
    k = a.nb(P)
    P = a.cote / k
    w = a.bruit(1, 12, 0.5, fil=6, axe=1) * F(0.05) + a.bruit(10, 50) * F(0.1)
    y = k * a.V + w
    i = np.floor(y)
    x = 2 * (y - i) - 1
    e = a.rng.normal(0, 1, k).clip(-2, 2).astype(F)[i.astype(int) % k]
    m = int(a.u(0.01, 0.04) * a.cote**2)  # petits amas aux reprises de couche
    q = a.points(m)
    q[1] = (np.floor(q[1] / P) + 0.5) * P
    amas = np.minimum(a.lignes((*q[:, :, None], F(0.35)), 0.16), 1.5)
    h = F(P * a.u(0.25, 0.42)) * _dome(x * F(0.97)) + F(0.012) * e + F(0.09) * amas + F(0.004) * a.bruit(0.4, 3, 0.4, fil=2, axe=1)
    return dict(h=h, r=F(0.08) * a.bruit(0.4, 6, 0.5, fil=10, axe=1) + F(0.15) * (1 - _dome(x)), c=a.couleur((e, 0.02)), periode=P, creux=0.25)


@_famille("relief", "plastique caoutchouc metal", "picots espacés")
def picots(a):
    P = a.lu(3, 8)
    a.grille(np.clip(P * 10, 42, 84))
    nu, nv = a.nb(P), a.nb(P)
    X, Y = nu * a.U, nv * a.V
    d = np.hypot((X - np.floor(X) - F(0.5)) * F(a.cote / nu), (Y - np.floor(Y) - F(0.5)) * F(a.cote / nv))
    R = P * a.u(0.16, 0.3)
    b = _dome(d / F(R)) if a.oui(0.6) else np.clip(1 - d / F(R), 0, 1)
    return _moule(a, F(R * a.u(0.35, 0.65)) * b, a.u(0.01, 0.05)) | dict(periode=P, creux=0.25)


@_famille("relief", "plastique cuir ceramique caoutchouc", "écailles")
def ecailles(a):
    P = a.lu(3.5, 10)
    a.grille(np.clip(P * 10, 46, 90))
    nu, nv = a.nb(P), a.nb(P * a.u(0.45, 0.7), 2)
    pu, pv = a.cote / nu, a.cote / nv
    X, Y = nu * a.U, nv * a.V
    h = np.full((a.n, a.n), F(-9))
    R = 0.62 * pu
    inc = a.u(0.12, 0.2)
    for k in (-1, 0, 1, 2):  # chaque écaille recouvre les rangs suivants
        i = np.floor(Y) - k
        x = X + F(0.5) * (i % 2)
        dx, dy = (x - np.floor(x) - F(0.5)) * F(pu), (Y - i) * F(pv)
        d = np.hypot(dx, dy) / F(R)
        z = np.where((d < 1) & (dy > -0.5 * pv), F(inc) * dy - F(0.16 * R) * dx * dx / F(R * R) - F(0.1 * R) * _marche(d, 0.85, 1.0), F(-9))
        np.maximum(h, z, out=h)
    h = np.maximum(h, F(-0.25 * R))
    d = _moule(a, h, a.u(0.02, 0.05))
    return d | dict(periode=P, creux=0.4)


# ------------------------------------------------------------------------------------------------------------------------------------- couche A : métaux


@_famille("relief", "metal plastique", "moletage croisé")
def moletage_croise(a):
    P = a.lu(0.9, 2.4)
    a.grille(np.clip(P * 30, 32, 58))
    nu, nv = a.nb(P * np.sqrt(2)), a.nb(P * np.sqrt(2) * a.u(1, 1.9))
    X, Y = nu * a.U, nv * a.V
    p, q = _tri(X + Y), _tri(X - Y)
    b = np.minimum(np.minimum(p, q), F(a.u(0.6, 1.0)))
    f = a.bruit(0.15, 0.8, 0.3)
    return dict(h=F(P * a.u(0.18, 0.32)) * b + F(0.003) * f, r=F(0.2) * (F(0.5) - b) + F(0.05) * f, c=a.couleur((F(0.5) - b, -0.2)), s=F(-0.25) * _marche(b, 0.25, 0.0), periode=P, creux=0.35)


@_famille("relief", "metal plastique", "moletage droit")
def moletage_droit(a):
    P = a.lu(0.8, 2.0)
    a.grille(np.clip(P * 32, 32, 56))
    x = _tri(a.nb(P) * a.U)
    b = np.minimum(x, F(a.u(0.55, 1.0)))
    f = a.bruit(0.12, 0.6, 0.3, fil=4, axe=0)
    return dict(h=F(P * a.u(0.2, 0.34)) * b + F(0.003) * f, r=F(0.2) * (F(0.5) - x) + F(0.05) * f, c=a.couleur((F(0.5) - x, -0.2)), s=F(-0.25) * _marche(x, 0.2, 0.0), periode=P, creux=0.35)


@_famille("relief", "metal plastique", "métal brossé droit")
def brosse_droit(a):
    a.grille(a.u(60, 100))
    L = a.lu(15, 60)
    f = a.bruit(a.u(0.12, 0.3), a.u(0.8, 2.5), a.u(0, 0.5), fil=L) + F(0.6) * a.bruit(0.15, 0.6, 0, fil=L / 4)
    x, y = a.points(int(a.u(40, 160)))
    t = a.lignes(a.traits(x, y, a.rng.normal(0, 0.012, len(x)), a.rng.uniform(8, 45, len(x)), 0, 0, 0.3), a.u(0.06, 0.12))
    h = a.pente(f - F(1.5) * t, a.u(0.06, 0.16))
    b = a.bruit(0.5, 6, 0.3, fil=L)
    return dict(h=h, r=F(0.13) * b + F(0.06) * f, c=a.couleur((b, 0.03)), s=F(-0.04) * np.abs(b), periode=0.5, creux=0)


def _disques(a, x, y, R):
    """Disques posés l'un sur l'autre : distance au centre (mm) et numéro du disque du dessus."""
    ro, num = np.zeros((a.n, a.n), F), np.zeros((a.n, a.n), F)
    d = lambda k, dx, dy: np.where((q := np.sqrt(dx * dx + dy * dy)) < R[k], q, F(np.nan))
    a.tampons(x, y, R, d, ro, "pose")
    a.tampons(x, y, R, lambda k, dx, dy: np.where(dx * dx + dy * dy < R[k] ** 2, F(k), F(np.nan)), num, "pose")
    return ro, num.astype(np.int32)


def _gravure_ronde(a, ro, num, lo, hi, essais=24):
    """Rayures concentriques : un profil au hasard lu selon la distance au centre, un parmi `essais` par disque."""
    m = 2048
    f = np.fft.rfftfreq(m, a.p / 2)
    s = (a.rng.normal(size=(essais, len(f))) + 1j * a.rng.normal(size=(essais, len(f)))) * np.exp(-0.7 * (lo * f) ** 4) * (1 - np.exp(-((hi * f) ** 4)))
    t = np.fft.irfft(s, m, axis=1).astype(F)
    t /= t.std()
    return t.ravel().take((num % essais) * m + np.minimum(ro / F(a.p / 2), m - 1).astype(np.int32) % m)


@_famille("relief", "metal", "métal brossé en ronds")
def brosse_circulaire(a):
    a.grille(a.u(70, 110))
    R0 = a.lu(9, 26)
    nb = int(5.5 * (a.cote / R0) ** 2 / np.pi) + 4
    x, y = a.points(nb)
    ro, num = _disques(a, x, y, a.rng.uniform(0.75, 1.25, nb) * R0)
    f = _gravure_ronde(a, ro, num, a.u(0.15, 0.3), a.u(0.8, 2))
    b = a.bruit(2, 20, 0.7)
    return dict(h=a.pente(f, a.u(0.05, 0.13)), r=F(0.05) * f + F(0.06) * b, c=a.couleur((b, 0.02)), periode=0.5, creux=0)


@_famille("relief", "metal plastique", "métal tourné")
def tourne(a):
    P = a.lu(0.18, 0.8)
    a.grille(np.clip(P * 170, 44, 90))
    k = a.nb(P)
    P = a.cote / k
    rond = a.oui(0.35)  # face dressée : cercles autour du centre de la tuile
    fil = dict() if rond else dict(fil=30)
    w = F(0.05 if rond else 0.15) * a.bruit(4 * P, 30 * P, 0.5, **fil)
    y = k * (np.hypot(a.U - F(0.5), a.V - F(0.5)) if rond else a.V) + w
    i = np.floor(y)
    x = 2 * (y - i) - 1
    e = a.rng.normal(0, 1, 4 * k).clip(-2, 2).astype(F)[i.astype(int) % k]
    b = a.bruit(1, 8, 0.4, **fil)
    h = a.pente(x * x * F(P * 0.1) + F(0.012 * P) * e, a.u(0.05, 0.16)) + a.pente(a.bruit(0.15, 0.5), 0.012)
    return dict(h=h, r=F(0.08) * b + F(0.04) * e, c=a.couleur((b, 0.02)), periode=P, creux=0.05)


@_famille("relief", "metal plastique", "métal fraisé (arcs)")
def fraise(a):
    W = a.lu(8, 24)
    a.grille(np.clip(W * 4, 48, 92))
    nv = a.nb(W)
    W = a.cote / nv
    P = a.lu(0.35, 1.4)
    k = a.nb(P)
    P = a.cote / k
    R = W * a.u(0.52, 0.8)
    y = nv * a.V
    i = np.floor(y).astype(int) % nv
    dy = (y - np.floor(y) - F(0.5)) * F(W)
    sens = np.where(np.arange(nv) % 2 == 0, F(1), F(-1))[i] if a.oui(0.6) else F(1)
    q = np.sqrt(np.maximum(F(R * R) - dy * dy, 0)) / F(P)
    tours = k * a.U
    def passe(z):
        j = np.floor(z)
        x = 2 * (z - j) - 1
        e = a.rng.normal(0, 1, k).clip(-2, 2).astype(F)[(j.astype(int) + 7 * i) % k]
        return x * x + F(0.3) * e, e
    h, e = passe(tours - sens * q)
    if a.oui():  # la fraise repasse derrière : arcs croisés
        h2, _ = passe(tours + sens * q)
        h = np.minimum(h, h2 + F(0.25))
    b = a.bruit(2, 20, 0.7)
    dec = a.rng.normal(0, 1, nv).astype(F)[i]
    h = a.pente(h, a.u(0.05, 0.14)) + F(0.012) * dec + a.pente(a.bruit(0.15, 0.5), 0.015)
    return dict(h=h, r=F(0.06) * b + F(0.04) * e + F(0.04) * dec, c=a.couleur((b, 0.02)), periode=P, creux=0.05)


@_famille("relief", "metal ceramique plastique", "surface sablée")
def sable(a):
    a.grille(a.u(32, 50))
    P = a.lu(0.2, 0.55)
    f = a.bruit(0.4 * P, 2 * P, 0.2)
    h = a.pente(-np.abs(f) if a.oui() else f, a.u(0.12, 0.26))
    b = a.bruit(2, 25, 1)
    return dict(h=h, r=F(0.06) * b, c=a.couleur((b, 0.02)), periode=P, creux=0.1)


@_famille("relief", "metal", "métal martelé")
def martele(a):
    P = a.lu(3.5, 11)
    a.grille(np.clip(P * 11, 48, 92))
    w = a.cellules(P, gigue=a.u(0.45, 0.9), onde=a.bruit(P, 4 * P), ond=0.06)
    fin = a.rng.uniform(0.7, 1.2, w.nb).astype(F)[w.num]
    h = a.pente(np.minimum(w.f1, F(0.9)) ** 2 * fin + F(0.03) * w.f1, a.u(0.1, 0.24)) + a.pente(a.bruit(0.4, 3, 0.5), 0.012)
    b = _marche(w.f2 - w.f1, 0.25, 0.0)
    return dict(h=h, r=F(-0.12) * b + F(0.05) * a.bruit(2, 20, 0.8), c=a.couleur((w.f1, 0.1)), periode=P, creux=0.12)


@_famille("relief", "metal", "fonderie au sable")
def fonderie(a):
    a.grille(a.u(44, 72))
    f, g = a.bruit(0.25, 1.1, 0.2), a.bruit(1.2, 7, 0.7)
    q = np.maximum(a.bruit(0.6, 2.2) - F(1.7), 0)
    h = a.pente(f + F(1.1) * g - F(2.2) * q, a.u(0.18, 0.34))
    return dict(h=h, r=F(0.06) * g, c=a.couleur((g, 0.05), (q, -0.2)), s=F(-0.12) * np.abs(g) - F(0.3) * q, periode=1.2, creux=0.25)


@_famille("relief", "metal caoutchouc", "tôle gaufrée")
def tole_gaufree(a):
    P = a.lu(10, 24)
    a.grille(np.clip(P * 4, 60, 110))
    k = a.nb(P, 2)
    P = a.cote / k
    m, L, l, H = a.un(1, 1, 2, 3, 5), P * a.u(0.36, 0.46), P * a.u(0.09, 0.13), a.u(0.28, 0.42)
    if m > 2:
        l *= 0.55
    H *= l
    ix, iy = np.meshgrid(np.arange(k), np.arange(k))
    sens = np.pi / 4 * (1 - 2 * ((ix + iy) % 2)) if a.oui(0.7) else np.pi / 2 * ((ix + iy) % 2)
    d2 = np.zeros((a.n, a.n), F)
    x0, y0, q0 = (ix.ravel() + 0.5) * P, (iy.ravel() + 0.5) * P, sens.ravel()
    e = 2.6 * l
    for t in range(m):
        o = (t - (m - 1) / 2) * e
        c, s = np.cos(q0), np.sin(q0)

        def f(i, dx, dy, c=c, s=s):
            u, v = dx * F(c[i]) + dy * F(s[i]), dy * F(c[i]) - dx * F(s[i])
            z = 1 - (np.abs(u) / F(L)) ** 2 - np.abs(v) / F(l)
            return F(H) * _marche(z, 0, 1.1)
        a.tampons((x0 - o * s) % a.cote, (y0 + o * c) % a.cote, L * 1.02, f, d2)
    b = a.bruit(2, 20, 0.8)
    use = _marche(d2, 0.6 * H, H)
    return dict(h=d2 + a.pente(a.bruit(0.3, 2.5, 0.4), a.u(0.01, 0.03)) + a.pente(a.bruit(10, 50, 1), 0.006), r=F(0.07) * b - F(0.25) * use, c=a.couleur((b, 0.03)), periode=P, creux=0.15)


@_famille("relief", "metal", "guilloché")
def guilloche(a):
    if a.oui(0.55):  # perlage : petits ronds polis alignés, chacun mord sur le précédent
        R = a.lu(2.2, 6)
        a.grille(np.clip(R * 14, 40, 72))
        nu, nv = a.nb(1.25 * R), a.nb(1.3 * R)
        jx, jy = np.meshgrid(np.arange(nu), np.arange(nv))
        x = ((jx.ravel() + 0.5) / nu * a.cote + a.rng.normal(0, 0.02 * R, nu * nv)) % a.cote
        ro, num = _disques(a, x, (jy.ravel() + 0.5) / nv * a.cote, np.full(nu * nv, R))
        f = _gravure_ronde(a, ro, num, 0.14, 0.7) + F(2.5) * np.sin(TAU * ro / F(R / a.un(4, 6, 8)))
        h, P = a.pente(f, a.u(0.07, 0.14)), R
    else:  # tour à guillocher : ondes serrées déphasées de rang en rang
        P = a.lu(0.7, 1.6)
        a.grille(np.clip(P * 48, 40, 64))
        nv, nu = a.nb(P, 2), a.nb(P * a.u(3, 7))
        y = nv * a.V + F(a.u(0.4, 1.4)) * np.sin(TAU * nu * a.U)
        z = nv * a.V - F(a.u(0.4, 1.4)) * np.sin(TAU * nu * a.U)
        h = np.minimum(_tri(y), _tri(z)) if a.oui() else _tri(y)
        h = a.pente(h, a.u(0.12, 0.22))
    b = a.bruit(3, 25, 0.8)
    return dict(h=h + a.pente(a.bruit(0.15, 0.5), 0.01), r=F(0.06) * b, c=a.couleur((b, 0.02)), periode=P, creux=0.08)


# ------------------------------------------------------------------------------------------------------- couche A : bois, papier, céramique, pierre


def _cernes(a, P, long):
    """Cernes du bois dans le sens de v : phase en nombre de cernes, avec de lentes ondulations."""
    k = a.nb(P)
    return k * a.U + F(a.u(0.25, 0.8)) * a.bruit(2.5 * P, 12 * P, 0.8, fil=long, axe=0) + F(a.u(0, 0.6)) * a.bruit(25, 90)


@_famille("relief", "bois", "bois à pores")
def bois_pores(a):
    P = a.lu(1.8, 6)
    a.grille(np.clip(P * 16, 56, 96))
    x = _cernes(a, P, a.u(25, 60))
    x = x - np.floor(x)
    tardif = x ** F(a.u(2, 4)) * _marche(x, 1.0, 0.93)
    nb = int(a.u(0.7, 2.2) * a.cote**2)
    px, py = a.points(nb)
    densite = x[(py / a.p).astype(int) % a.n, (px / a.p).astype(int) % a.n]
    garde = a.rng.random(nb) < 1.05 - densite * a.u(0.3, 1.0)
    px, py = px[garde], py[garde]
    pores = np.minimum(a.lignes(a.traits(px, py, a.rng.normal(np.pi / 2, 0.03, len(px)), a.rng.uniform(0.8, 5, len(px)), 0, 0, 0.3, serre=1.3), 0.08), 1.3)
    f = a.bruit(0.15, 1.2, 0.4, fil=8, axe=0)
    g = a.u(0.15, 0.45)
    brun = np.array([0.75, 1.0, 1.3])
    return dict(h=F(-a.u(0.03, 0.06)) * pores + F(0.004) * f + F(0.01) * tardif, r=F(0.2) * pores - F(0.12) * tardif + F(0.05) * f,
                c=a.couleur((tardif, -g * brun), (pores, -0.45 * brun), (f, 0.05 * brun), (a.bruit(6, 60, 1), 0.05 * brun)), periode=P, creux=0.25)


@_famille("relief", "bois", "bois brossé")
def bois_brosse(a):
    P = a.lu(2, 7)
    a.grille(np.clip(P * 14, 56, 96))
    x = _cernes(a, P, a.u(20, 50))
    x = x - np.floor(x)
    dur = x ** F(1.6) * _marche(x, 1.0, 0.9)
    f, g = a.bruit(0.15, 0.7, 0.2, fil=10, axe=0), a.bruit(0.5, 2, 0.3, fil=18, axe=0)
    brun = np.array([0.75, 1.0, 1.3])
    h = F(P * a.u(0.035, 0.075)) * dur + (F(0.014) * f + F(0.03) * g) * (F(1.2) - dur)
    return dict(h=h, r=F(-0.15) * dur + F(0.05) * f, c=a.couleur((dur, -a.u(0.1, 0.4) * brun), (g, 0.07 * brun), (f, 0.05 * brun)), periode=P, creux=0.35)


@_famille("relief", "papier", "papier")
def papier(a):
    a.grille(a.u(50, 80))
    nb = int(0.8 * a.cote**2)
    f = a.lignes(a.traits(*a.points(nb), a.rng.uniform(0, 6.3, nb), a.rng.uniform(0.8, 3, nb), a.rng.normal(0, 0.3, nb), 0, 0.2, serre=1.5), 0.05)
    f = np.tanh(F(0.6) * f)
    m = a.bruit(1, 8, 0.5)
    h = a.pente(f + F(0.8) * a.bruit(0.25, 0.9, 0.2) + F(0.8) * m, a.u(0.05, 0.12))
    verge = a.oui(0.3)
    if verge:
        h = h + F(0.012) * np.sin(TAU * a.nb(a.u(1, 1.4)) * a.V)
    return dict(h=h + F(0.05) * a.bruit(15, 70, 1), r=F(0.04) * m, c=a.couleur((m, 0.02), (f, 0.04)), periode=1.2, creux=0.08)


@_famille("relief", "papier", "carton ondulé")
def carton_ondule(a):
    P = a.lu(3, 8.5)
    a.grille(np.clip(P * 12, 50, 90))
    k = a.nb(P)
    x = k * a.U + F(0.05) * a.bruit(8, 40)
    nu = a.oui(0.4)  # cannelures à nu, ou devinées sous la couverture
    b = F(0.5) + F(0.5) * np.cos(TAU * x)
    f, m = a.bruit(0.2, 1.0, 0.3), a.bruit(1, 10, 0.5)
    h = F(P * (a.u(0.12, 0.2) if nu else a.u(0.012, 0.03))) * b + a.pente(f + F(0.7) * m, a.u(0.05, 0.1))
    fib = a.bruit(0.3, 2, 0.3, fil=4, axe=0)
    return dict(h=h, r=F(0.05) * m, c=a.couleur((m, 0.03), (fib, (0.03, 0.04, 0.05)), (b, 0.06)), periode=P, creux=0.3 if nu else 0.1)


@_famille("relief", "ceramique", "céramique tournée")
def ceramique_tournee(a):
    P = a.lu(1.8, 9)
    a.grille(np.clip(P * 14, 54, 96))
    k = a.nb(P)
    x = k * a.V + F(0.35) * a.bruit(2 * P, 12 * P, 0.5, fil=60) + F(0.05) * a.bruit(8, 40)
    f, g = a.bruit(0.5 * P, 3 * P, 0.5, fil=70), a.bruit(0.25, 1.5, 0.4, fil=6)
    h = a.pente(_tri(x) ** F(1.3) + F(0.35) * f, a.u(0.06, 0.16)) + a.pente(g, a.u(0.01, 0.05))
    q = np.minimum(a.lignes((*a.points(int(0.03 * a.cote**2))[:, :, None], F(0.3)), 0.13), 1)
    return dict(h=h - F(0.05) * q, r=F(0.06) * g, c=a.couleur((f, 0.03), (q, -0.3), (a.bruit(3, 30, 1), 0.03)), periode=P, creux=0.1)


@_famille("relief", "ceramique plastique metal", "émail ou laque peau d'orange")
def peau_orange(a):
    P = a.lu(1.0, 4)
    a.grille(np.clip(P * 26, 46, 86))
    h = a.pente(a.bruit(0.7 * P, 2.6 * P, 0.3), a.u(0.02, 0.06))
    x, y = a.points(int(a.u(0, 0.01) * a.cote**2) + 1)
    pique = a.lignes((x[:, None], y[:, None], F(0.5)), 0.18)
    b = a.bruit(5, 40, 1)
    return dict(h=h - F(0.05) * np.minimum(pique, 1), r=F(0.04) * b, c=a.couleur((b, 0.02), (h / F(h.std() + 1e-9), 0.015)), periode=P, creux=0.02)


@_famille("relief", "ceramique", "craquelure d'émail")
def craquelure_email(a):
    P = a.lu(4, 13)
    a.grille(np.clip(P * 9, 54, 100))
    o = a.onde(P)
    w, v = a.cellules(P, gigue=1, onde=o, ond=0.12), a.cellules(P * 0.42, gigue=1, onde=o, ond=0.12)
    q = _marche(a.bruit(P, 5 * P), -0.2, 1.0)
    l1, l2 = F(0.12 / w.pu), F(0.1 / v.pu)
    f = np.maximum(np.exp(-(((w.f2 - w.f1) / l1) ** 2)), F(0.75) * q * np.exp(-(((v.f2 - v.f1) / l2) ** 2)))
    h = a.pente(a.bruit(1.5, 8, 0.5), a.u(0.008, 0.025)) - F(0.03) * f
    return dict(h=h, r=F(0.5) * f + F(0.03) * o, c=a.couleur((f, a.ton(a.u(-1.0, -0.35), 0.15) * [0.8, 1, 1.2]), (o, 0.02)), s=F(-0.2) * f, periode=P, creux=0.1)


@_famille("relief", "pierre", "pierre grenue")
def pierre_grenue(a):
    P = a.lu(0.9, 3.2)
    a.grille(np.clip(P * 28, 42, 76))
    o = a.bruit(0.35 * P, 3 * P, 1.2)
    w = a.cellules(P, gigue=1, onde=o, ond=0.12)
    t = a.rng.random(w.nb)
    p1, p2 = a.u(0.08, 0.3), a.u(0.3, 0.6)
    clair = np.where(t < p1, -a.u(0.7, 1.6), np.where(t < p1 + p2, a.u(0.1, 0.35), 0)) + a.rng.normal(0, 0.08, w.nb)
    rose = np.where((t > p1) & (t < p1 + 0.5 * p2), a.u(0, 0.25), 0)
    g, j = clair.astype(F)[w.num], rose.astype(F)[w.num]
    brut = a.oui(0.6)
    k = a.rng.normal(0, 1, w.nb).clip(-2, 2).astype(F)[w.num]
    pli = (a.rng.normal(0, 1, (2, w.nb))).astype(F)
    fac = pli[0][w.num] * w.dx + pli[1][w.num] * w.dy  # chaque grain est une facette
    h = a.pente(k * F(0.2) + F(0.5) * fac + F(0.3) * o, a.u(0.15, 0.32) if brut else a.u(0.012, 0.04)) + a.pente(a.bruit(0.15, 0.5), 0.08 if brut else 0.01)
    return dict(h=h, r=F(0.1) * k + F(0.05) * o, c=a.couleur((g, 1.0), (j, (0.4, -0.1, -0.3)), (o, 0.05)), periode=P, creux=0.2 if brut else 0.02)


@_famille("relief", "pierre", "béton")
def beton(a):
    a.grille(a.u(60, 100))
    nb = int(a.u(0.02, 0.07) * a.cote**2)
    x, y = a.points(nb)
    R = np.minimum(0.25 + a.rng.exponential(a.u(0.2, 0.55), nb), 2.8)
    b = a.tampons(x, y, R, lambda k, dx, dy: F(R[k] * 0.8) * _dome(dx / F(R[k]), dy / F(R[k])))
    f, g, m = a.bruit(0.25, 0.9, 0.2), a.bruit(0.8, 6, 0.6), a.bruit(8, 70, 1)
    t = _marche(b, 0.0, 0.15)
    h = a.pente(f + F(0.9) * g, a.u(0.08, 0.2)) - b
    return dict(h=h, r=F(0.05) * m + F(0.05) * t, c=a.couleur((m, 0.09), (g, 0.035), (f, 0.03), (t, -0.3)), periode=3, creux=0.35)


# ------------------------------------------------------------------------------------------------------------------------------------- couche B : états
# Un état marque la même matière : motif local, irrégulier, filaire ou taché. Hors du motif, h et s valent zéro et r, c restent plats.


DUR = "metal plastique ceramique bois cuir caoutchouc pierre"


def _rayer(a, traits, larg, prof, bourrelet=0.3):
    """Sillons en V doux avec bourrelets. Rend (relief, masque 0..1 des traits)."""
    m, l = a.lignes(traits, 0.42 * larg, 1.0 * larg)
    return F(-prof) * (m - F(bourrelet) * l * F(1.4)), np.clip(m, 0, 1.3)


@_famille("etat", DUR, "rayures fines isolées")
def rayures_fines(a):
    a.grille(a.u(60, 100))
    h, m = 0, 0
    for _ in range(2):
        nb, l = int(a.lu(25, 90)), a.u(0.06, 0.2)
        t = a.traits(*a.points(nb), a.rng.uniform(0, 6.3, nb), a.rng.gamma(2, a.u(5, 14), nb).clip(3, 80), a.rng.normal(0, 0.012, nb), 0.06, 0.3)
        t = (*t[:2], t[2] * a.rng.uniform(0.35, 1.1, (nb, 1)).astype(F))
        dh, dm = _rayer(a, t, l, a.u(0.12, 0.3) * l)
        h, m = h + dh, m + dm
    m = np.minimum(m, 1.2)
    return dict(h=h, r=F(a.u(0.3, 0.6)) * m, c=a.couleur((m, a.u(0.05, 0.25))), periode=20)


@_famille("etat", DUR, "rayures croisées")
def rayures_croisees(a):
    a.grille(a.u(60, 90))
    h, m = 0, 0
    q = a.u(0, 3.1)
    for k in range(3):
        nb, l = int(a.lu(60, 170)), a.u(0.09, 0.2)
        t = a.traits(*a.points(nb), q + (k % 2) * a.u(0.7, 1.6) + a.rng.normal(0, 0.18, nb), a.rng.gamma(3, 6, nb).clip(3, 60), a.rng.normal(0, 0.01, nb), 0.04, 0.35)
        t = (*t[:2], t[2] * a.rng.uniform(0.3, 1.1, (nb, 1)).astype(F))
        dh, dm = _rayer(a, t, l, a.u(0.1, 0.24) * l)
        h, m = h + dh, m + dm
    m = np.minimum(m, 1.3)
    d = _marche(a.bruit(10, 50), -1.2, 0.8)
    return dict(h=h * (F(0.3) + F(0.7) * d), r=F(a.u(0.25, 0.5)) * m * d, c=a.couleur((m * d, a.u(0.04, 0.16))), periode=8)


@_famille("etat", DUR, "rayures profondes parallèles")
def rayures_profondes(a):
    a.grille(a.u(70, 110))
    g = a.rng.integers(5, 11)
    x, y, q, L = [], [], [], []
    for x0, y0 in a.points(g).T:  # chaque coup laisse un petit faisceau
        k, d, l = a.rng.integers(2, 9), a.u(0, 6.3), a.u(12, 45)
        o, e = a.rng.normal(0, a.u(0.8, 3), k), a.rng.normal(0, 3, k)
        x += list(x0 - np.sin(d) * o + np.cos(d) * e)
        y += list(y0 + np.cos(d) * o + np.sin(d) * e)
        q += list(d + a.rng.normal(0, 0.025, k))
        L += list(l * a.rng.uniform(0.5, 1.1, k))
    t = a.traits(np.array(x), np.array(y), np.array(q), np.array(L), a.rng.normal(0, 0.004, len(x)), 0.03, 0.2)
    t = (*t[:2], t[2] * a.rng.uniform(0.4, 1.2, (len(x), 1)).astype(F))
    l = a.u(0.25, 0.65)
    h, m = _rayer(a, t, l, a.u(0.16, 0.3) * l, 0.35)
    f = a.bruit(0.15, 0.6)
    return dict(h=h * (1 + F(0.12) * f), r=F(a.u(0.2, 0.5)) * m * (1 + F(0.3) * f), c=a.couleur((m, a.u(-0.35, 0.3))), periode=25, creux=0.15)


@_famille("etat", "metal plastique ceramique pierre cuir", "micro-rayures de lustrage en ronds")
def lustrage_circulaire(a):
    a.grille(a.u(60, 90))
    g, k = a.rng.integers(9, 18), int(a.u(35, 70))
    cx, cy = a.points(g)
    R0 = a.rng.uniform(5, 22, g)
    R = (R0[:, None] * a.rng.uniform(0.25, 1.1, (g, k))).ravel()
    th, L = a.rng.uniform(0, 6.3, g * k), R * a.rng.uniform(0.4, 2.0, g * k)
    x, y = np.repeat(cx, k) + R * np.cos(th), np.repeat(cy, k) + R * np.sin(th)
    # `traits` part du point avec l'angle du milieu : l'angle initial est la tangente, la courbure referme le cercle
    t = a.traits(x, y, th + np.pi / 2 + L / R / 2, L, 1 / R, 0, 0.35)
    t = (*t[:2], t[2] * a.rng.uniform(0.2, 1.0, (g * k, 1)).astype(F))
    l = a.u(0.07, 0.13)
    h, m = _rayer(a, t, l, a.u(0.12, 0.25) * l, 0.2)
    b = a.bruit(4, 25, 1)
    return dict(h=h, r=F(a.u(0.25, 0.5)) * np.minimum(m, 1.3) + F(0.02) * b, c=a.couleur((np.minimum(m, 1.3), 0.05)), periode=10)


@_famille("etat", "metal plastique ceramique cuir", "traces de doigts")
def traces_doigts(a):
    a.grille(a.u(70, 110))
    nb = int(a.u(4, 11) * (a.cote / 90) ** 2) + 2
    f = a.bruit(0.25, 1.2)
    x, y = a.points(nb)
    q, A, B = a.rng.uniform(0, 6.3, nb), a.rng.uniform(5, 7.5, nb), a.rng.uniform(7.5, 11.5, nb)
    pas, tourb = a.rng.uniform(0.42, 0.6, nb), a.rng.uniform(-3, 3, (nb, 2))
    etale, dose = a.rng.random(nb) < 0.3, a.rng.uniform(0.35, 1.0, nb)
    ang = a.rng.normal(0, 1, (nb, 3))

    def doigt(k, dx, dy):
        c, s = np.cos(q[k]), np.sin(q[k])
        u, v = (dx * F(c) + dy * F(s)) / F(A[k]), (dy * F(c) - dx * F(s)) / F(B[k])
        d = u * u + v * v
        bord = _marche(d + F(0.12) * np.sin(3 * np.arctan2(v, u + F(1e-6)) + F(ang[k, 0])), 1.0, 0.72)
        r = np.hypot(u * F(A[k]) - F(tourb[k, 0]), (v * F(B[k]) - F(tourb[k, 1])) * F(0.8)) + F(0.6) * np.sin(u * F(2.2) + F(ang[k, 1])) + F(0.9) * np.sin(v * F(2.0) + F(ang[k, 2]))
        crete = F(0.5) + F(0.5) * np.sin(TAU * r / F(pas[k]))
        return F(dose[k]) * bord * ((F(0.35) + F(0.65) * crete) if not etale[k] else F(0.6) + F(0.15) * crete)
    m = a.tampons(x, y, B * 1.05, doigt)
    m = m * np.clip(F(0.8) + F(0.35) * a.bruit(1.5, 7) + F(0.15) * f, 0.05, 1.3)
    e = a.un(1, 1, -0.5)
    return dict(h=F(0.002) * m, r=F(e * a.u(0.45, 0.85)) * m, c=a.couleur((m, a.u(-0.08, 0.04))), s=F(-a.u(0.15, 0.4)) * np.minimum(m, 1), periode=0.5)


@_famille("etat", "metal plastique ceramique cuir caoutchouc bois papier", "traces de gras")
def traces_gras(a):
    a.grille(a.u(70, 120))
    nb = int(a.u(5, 12))
    d = a.u(0, 6.3)
    t = a.traits(*a.points(nb), d + a.rng.normal(0, 0.7, nb), a.rng.uniform(6, 45, nb), a.rng.normal(0, 0.03, nb), 0.2, 0.3)
    m = np.minimum(a.lignes(t, a.u(2, 5)), 1.4)
    fil = a.bruit(0.25, 1.6, 0.2) * F(0.6) + F(0.5) * a.bruit(2, 9, 0.5)
    m = _marche(m + F(0.22) * a.bruit(1.5, 10, 0.7), 0.25, 0.95) * np.clip(F(0.75) + F(0.3) * fil, 0, 1.4)
    e = a.un(-0.45, 0.4)
    return dict(h=F(0.0015) * m * fil, r=F(e) * m, c=a.couleur((m, a.ton(a.u(-0.22, -0.06), 0.01))), s=F(-0.12) * np.minimum(m, 1) if e > 0 else None, periode=10)


@_famille("etat", "metal plastique ceramique bois cuir pierre papier", "taches d'eau séchée (anneaux)")
def taches_eau(a):
    a.grille(a.u(60, 100))
    nb = int(a.u(0.004, 0.014) * a.cote**2) + 3
    x, y = a.points(nb)
    R = a.rng.lognormal(np.log(a.u(1.2, 3)), 0.6, nb).clip(0.5, 11)
    dose, ph, l = a.rng.uniform(0.3, 1, nb), a.rng.uniform(0, 6.3, (nb, 3)), a.u(0.15, 0.4)

    def tache(k, dx, dy):
        r, t = np.sqrt(dx * dx + dy * dy), np.arctan2(dy, dx)
        r = r * (1 + F(0.09) * np.sin(2 * t + F(ph[k, 0])) + F(0.05) * np.sin(3 * t + F(ph[k, 1])) + F(0.03) * np.sin(5 * t + F(ph[k, 2])))
        e, L = r - F(0.86 * R[k]), F(l * (0.6 + 0.15 * R[k]))
        anneau = np.where(e > 0, np.exp(-((e / (F(0.45) * L)) ** 2)), np.exp(e / L))
        return F(dose[k]) * np.where(r < F(1.2 * R[k]), anneau + F(0.12) * (e < 0) + F(0.3) * np.exp(-(((e + F(0.35 * R[k])) / (F(0.5) * L)) ** 2)) * (k % 3 == 0), 0)
    m = a.tampons(x, y, 1.25 * R, tache) * np.clip(1 + F(0.3) * a.bruit(0.4, 3, 0.4), 0.2, 1.6)
    clair = a.u(0.08, 0.35) * a.un(1, 1, -1)
    return dict(h=F(0.006) * m, r=F(a.u(0.35, 0.7)) * m, c=a.couleur((m, clair)), s=F(-a.u(0.15, 0.5)) * np.minimum(m, 1), periode=float(R.mean() * 2))


@_famille("etat", "metal plastique ceramique pierre bois caoutchouc", "coulures")
def coulures(a):
    a.grille(a.u(80, 130))
    nb = int(a.u(6, 16))
    x, y = a.points(nb)
    L, l = a.rng.uniform(15, 0.8 * a.cote, nb), a.rng.uniform(0.5, 1.9, nb)
    m = 0
    for k0, larg in enumerate((0.7, 1.4)):
        s = slice(k0, None, 2)
        t = a.traits(x[s], y[s], np.full(len(x[s]), np.pi / 2), L[s], 0, 0.05, 0.03)
        w, l2 = a.lignes(t, larg, 0.5 * larg)
        plein, coeur = _marche(w, 0.25, 0.6), _marche(w, 0.55, 0.95)
        m = np.maximum(m, plein * (F(0.45) + F(0.55) * (1 - coeur)))
    g = np.clip(1 + F(0.4) * a.bruit(1, 12, 0.6, fil=10, axe=0) + F(0.15) * a.bruit(0.3, 1.5), 0.1, 2)
    gx, gy = x, (y + L) % a.cote
    gouttes = a.tampons(gx, gy, 1.6 * l, lambda k, dx, dy: _marche(np.hypot(dx, dy * F(0.75)), 1.3 * l[k], 0.7 * l[k]) * F(0.9))
    m = np.maximum(m, gouttes) * g
    ton = a.ton(a.u(-0.45, -0.1), 0.04) if a.oui(0.65) else a.ton(a.u(0.1, 0.3), 0.03)
    return dict(h=F(0.01) * m, r=F(a.u(0.2, 0.5) * a.un(1, 1, -1)) * m, c=a.couleur((m, ton)), s=F(-a.u(0.1, 0.4)) * np.minimum(m, 1), periode=6)


@_famille("etat", DUR + " tissu mousse papier", "poussière")
def poussiere(a):
    a.grille(a.u(60, 100))
    d = np.exp(F(0.7) * a.bruit(5, 40, 0.8))
    m = 0
    for dens, t in ((a.u(2, 5), 0.07), (a.u(0.4, 1), 0.13), (a.u(0.03, 0.1), 0.24)):
        x, y = a.points(int(dens * a.cote**2))
        g = a.filtre(a.semer(x, y, a.rng.uniform(0.3, 1, len(x))), np.hypot(t, 0.4 * a.p)) * F(TAU * t * t)
        m = m + np.clip(g, 0, 1)
    nb = int(0.012 * a.cote**2)
    f = a.lignes(a.traits(*a.points(nb), a.rng.uniform(0, 6.3, nb), a.rng.uniform(1, 5, nb), a.rng.normal(0, 0.5, nb), 0.5), 0.06)
    m = np.minimum(np.clip(m * d, 0, 1.2) + F(0.8) * np.clip(f, 0, 1), 1.3)
    voile = F(0.25) * np.clip(d, 0.3, 2.5)
    return dict(h=F(0.006) * m, r=F(0.5) * m + F(0.25) * voile, c=a.couleur((m + F(0.6) * voile, a.ton(a.u(0.2, 0.5), 0.03))), s=F(-0.45) * np.minimum(m, 1) - F(0.3) * voile, periode=1)


@_famille("etat", DUR + " tissu mousse papier", "saleté incrustée")
def salete_incrustee(a):
    a.grille(a.u(60, 100))
    P = a.lu(1, 4)
    w = a.cellules(P, gigue=1, onde=a.onde(P), ond=0.14)
    joint = np.exp(-(((w.f2 - w.f1) / F(0.16)) ** 2))
    g = a.bruit(0.3, 3, 0.5)
    q = a.bruit(6, 40, 1) + F(0.35) * g
    m = np.clip(_marche(q, -0.6, 1.3) * (F(0.45) + F(0.55) * joint) + F(0.8) * _marche(g + F(0.5) * q, 1.3, 2.2), 0, 1)
    return dict(h=F(0.012) * m, r=F(a.u(0.15, 0.4)) * m, c=a.couleur((m, a.u(0.4, 0.9) * np.array([-0.75, -0.9, -1.15]))), s=F(-a.u(0.3, 0.7)) * m, periode=P)


@_famille("etat", "metal", "piqûres de corrosion")
def piqures(a):
    a.grille(a.u(50, 80))
    d = np.exp(F(1.1) * a.bruit(5, 30, 0.7))
    nb = int(a.u(0.12, 0.4) * a.cote**2)
    x, y = a.points(nb)
    k = a.rng.random(nb) * 2.5 < d[(y / a.p).astype(int) % a.n, (x / a.p).astype(int) % a.n]
    x, y = x[k], y[k]
    R = a.rng.lognormal(np.log(0.22), 0.5, len(x)).clip(0.1, 1.0)
    e, o = a.rng.uniform(0.7, 1.4, len(x)), a.rng.uniform(0, 6.3, len(x))
    p = a.tampons(x, y, 1.3 * R, lambda k, dx, dy: F(min(R[k], 0.5)) * np.clip(1 - (dx * dx * F(e[k]) + dy * dy / F(e[k])) / F(R[k] ** 2) * (1 + F(0.12) * np.sin(3 * np.arctan2(dy, dx) + F(o[k]))), 0, 1))
    t = _marche(p, 0.01, 0.12)
    halo = np.clip(a.filtre(t, 0.7), 0, 1)
    v = F(0.5) * _marche(np.log(d), 0.2, 2)
    return dict(h=F(-0.3) * p, r=F(0.8) * t + F(0.5) * halo + F(0.2) * v, c=a.couleur((t + F(0.6) * halo, (-0.35, -0.45, -0.6))), s=F(-1.0) * t - F(0.45) * halo - F(0.12) * v, periode=1.5, creux=0.3)


@_famille("etat", "metal", "voile d'oxyde")
def voile_oxyde(a):
    a.grille(a.u(70, 120))
    q = a.bruit(4, 45, 1.2) + F(0.25) * a.bruit(0.8, 5, 0.6)
    m = _marche(q, -1.3, 2.3)
    p = _marche(a.bruit(0.4, 2, 0.3) + F(0.6) * q, 2.0, 2.9)
    return dict(h=F(0.003) * p, r=F(a.u(0.25, 0.5)) * m + F(0.25) * p, c=a.couleur((m, a.ton(a.u(-0.15, 0.1), 0.12)), (p, -0.2)), s=F(-a.u(0.25, 0.7)) * m - F(0.35) * p, periode=15)


@_famille("etat", "metal", "taches de rouille légères")
def rouille(a):
    a.grille(a.u(60, 100))
    nb = int(a.u(0.03, 0.12) * a.cote**2)
    d = np.exp(F(1.0) * a.bruit(8, 40, 0.8))
    x, y = a.points(nb)
    k = a.rng.random(nb) * 2.5 < d[(y / a.p).astype(int) % a.n, (x / a.p).astype(int) % a.n]
    x, y = x[k], y[k]
    R = a.rng.lognormal(np.log(0.6), 0.6, len(x)).clip(0.2, 4)
    g = a.bruit(0.25, 1.8, 0.4)
    b = a.tampons(x, y, 2.6 * R, lambda k, dx, dy: np.exp(-(dx * dx + dy * dy) / F((1.1 * R[k]) ** 2)))
    coeur = _marche(b + F(0.16) * g, 0.4, 0.75)
    halo = np.clip(b * (1 + F(0.35) * g), 0, 1)
    orange = np.array([0.35, -0.35, -1.1])
    return dict(h=F(0.012) * coeur * (1 + g * F(0.25)), r=F(0.75) * coeur + F(0.35) * halo, c=a.couleur((halo * F(0.6) + F(0.5) * coeur, orange)), s=F(-1.3) * coeur - F(0.4) * halo, periode=2.5, creux=0.15)


@_famille("etat", DUR, "polissage par plaques")
def polissage_plaques(a):
    a.grille(a.u(80, 130))
    q = a.bruit(9, 50, 1.2) + F(0.3) * a.bruit(1.2, 8, 0.8) + F(0.22) * a.bruit(0.3, 1.5, 0.2, fil=8, axe=a.un(0, 1))
    m = _marche(q, -1.6, 2.4)
    f = a.bruit(0.2, 0.8)
    return dict(h=a.pente(f, 0.035) * (1 - m), r=F(-a.u(0.4, 0.8)) * m, c=a.couleur((m, a.u(-0.12, 0.08))), periode=25)


@_famille("etat", DUR + " tissu", "usure moirée")
def usure_moiree(a):
    a.grille(a.u(70, 120))
    axe = a.un(0, 1)
    env = _marche(a.bruit(12, 60, 1), -1.5, 1.5)
    s = F(0.8) * a.bruit(0.4, 3.5, 0.4, fil=a.u(5, 14), axe=axe) + F(0.6) * a.bruit(3, 14, 0.5, fil=12, axe=axe) + F(0.7) * a.bruit(5, 40, 1.2)
    m = (F(0.25) + F(0.75) * env) * s
    return dict(h=F(0.004) * m, r=F(-a.u(0.18, 0.32)) * m, c=a.couleur((m, a.u(0.03, 0.09))), periode=5)


@_famille("etat", "plastique ceramique bois pierre metal", "éclats (chocs)")
def eclats(a):
    a.grille(a.u(60, 100))
    nb = int(a.u(0.003, 0.012) * a.cote**2) + 3
    x, y = a.points(nb)
    R = a.rng.lognormal(np.log(a.u(0.7, 1.5)), 0.5, nb).clip(0.35, 4)
    o = a.bruit(0.4, 2.5, 0.5)
    q = a.rng.uniform(0, 6.3, (nb, 6))
    c = a.rng.uniform(0.55, 1.0, (nb, 6))
    pen = a.rng.normal(0, 0.18, (nb, 2))

    def eclat(k, dx, dy):  # creux à pans, taillé par quelques demi-plans
        d = np.max([(dx * F(np.cos(q[k, i])) + dy * F(np.sin(q[k, i]))) / F(c[k, i] * R[k]) for i in range(6)] + [np.hypot(dx, dy) / F(1.25 * R[k])], 0)
        b = _marche(d, 1.0, 0.78)
        return b * F(min(0.32 * R[k], 0.7)) * np.clip(1 - F(0.55) * d + F(pen[k, 0]) * dx / F(R[k]) + F(pen[k, 1]) * dy / F(R[k]), 0.05, 2)
    p = a.tampons(x, y, 1.35 * R, eclat)
    t = _marche(p, 0.01, 0.1)
    return dict(h=-p * (1 + F(0.12) * o), r=F(a.u(0.2, 0.5)) * t * (1 + F(0.25) * o), c=a.couleur((t, a.ton(a.u(0.05, 0.3) * a.un(1, 1, -1), 0.02))), periode=8, creux=0.2)


@_famille("etat", "metal plastique cuir bois", "bosses et coups")
def bosses(a):
    a.grille(a.u(80, 130))
    nb = int(a.u(18, 45))
    x, y = a.points(nb)
    R = a.rng.lognormal(np.log(a.u(2, 4)), 0.45, nb).clip(1.2, 13)
    e, q, pr = a.rng.uniform(0.65, 1.0, nb), a.rng.uniform(0, 6.3, nb), a.rng.uniform(0.05, 0.13, nb)

    def bosse(k, dx, dy):
        c, s = F(np.cos(q[k])), F(np.sin(q[k]))
        d = np.hypot((dx * c + dy * s) / F(e[k] * R[k]), (dy * c - dx * s) / F(R[k]))
        return F(-pr[k] * e[k] * R[k]) * (np.exp(-F(2.2) * d ** F(2.4)) - F(0.12) * np.exp(-(((d - F(1.15)) / F(0.25)) ** 2)))
    h = a.tampons(x, y, 1.8 * R, bosse, mode="somme")
    m = np.clip(-h / F(0.3), 0, 1)
    f = a.bruit(0.3, 2, 0.4)
    return dict(h=h, r=F(0.18) * m * (1 + F(0.5) * f), c=a.couleur((m, -0.04)), periode=12)


@_famille("etat", "cuir", "plis de cuir")
def plis_cuir(a):
    a.grille(a.u(60, 100))
    q = a.u(-0.3, 0.3) + a.un(0, np.pi / 2)
    f = int(abs(np.sin(q)) > 0.7)
    n1, n2 = int(a.u(7, 16)), int(a.u(50, 130))
    t1 = a.traits(*a.points(n1), q + a.rng.normal(0, 0.15, n1), a.rng.uniform(15, 55, n1), a.rng.normal(0, 0.008, n1), 0.16, 0.35)
    t2 = a.traits(*a.points(n2), q + a.rng.normal(0, 0.35, n2), a.rng.uniform(3, 14, n2), a.rng.normal(0, 0.03, n2), 0.25, 0.4)
    l1, l2 = a.u(0.4, 0.8), a.u(0.18, 0.35)
    p1, g1 = a.lignes(t1, l1, 3.2 * l1)
    p2 = a.lignes(t2, l2)
    p1, g1, p2 = np.tanh(p1), np.tanh(F(0.8) * g1), np.tanh(p2)
    onde = a.bruit(0.8, 3, 0.3, fil=4, axe=0 if f else 1)
    h = F(-0.36 * l1) * p1 + F(0.3 * l1) * g1 - F(0.2 * l2) * p2 + F(0.025) * onde * g1
    crete = np.clip(g1 - p1, 0, 1)
    return dict(h=h, r=F(0.18) * p1 - F(a.u(0.15, 0.35)) * crete + F(0.08) * p2, c=a.couleur((p1, a.u(-0.45, 0.3)), (p2, -0.08), (crete, 0.08)), periode=12, creux=0.3)


@_famille("etat", "tissu", "bouloches")
def bouloches(a):
    a.grille(a.u(60, 100))
    d = np.exp(F(0.9) * a.bruit(10, 45, 0.8))
    x, y = a.points(int(a.u(0.02, 0.09) * a.cote**2) + 5)
    k = a.rng.random(len(x)) * 2 < d[(y / a.p).astype(int) % a.n, (x / a.p).astype(int) % a.n]
    x, y = x[k], y[k]
    R, ph = a.rng.lognormal(np.log(0.8), 0.35, len(x)).clip(0.35, 2.0), a.rng.uniform(0, 6.3, (len(x), 2))

    def boule(k, dx, dy):
        t = np.arctan2(dy, dx)
        r = np.hypot(dx, dy) / F(R[k]) * (1 + F(0.14) * np.sin(2 * t + F(ph[k, 0])) + F(0.05) * np.sin(3 * t + F(ph[k, 1])))
        return F(0.6 * R[k]) * np.clip(F(1.15) - r * r, 0, 1) ** F(0.7)
    b = a.tampons(x, y, 1.35 * R, boule)
    m = 5
    fib = a.lignes(a.traits(np.repeat(x, m), np.repeat(y, m), a.rng.uniform(0, 6.3, m * len(x)), a.rng.uniform(1, 4, m * len(x)), a.rng.normal(0, 0.6, m * len(x)), 0.4, 0.2), 0.06)
    t, fib = _marche(b, 0.02, 0.3), np.minimum(fib, 1)
    f = a.bruit(0.2, 1.0, 0.6)
    b = np.maximum(b + F(0.09) * f * t, 0)
    return dict(h=b + F(0.04) * fib, r=F(0.08) * t, c=a.couleur((t * (1 + F(0.4) * f), a.u(0.05, 0.3)), (fib, 0.12)), periode=8, creux=0.25)


@_famille("etat", "tissu cuir mousse caoutchouc", "peluches et fibres")
def peluches(a):
    a.grille(a.u(60, 100))
    nb = int(a.u(0.05, 0.16) * a.cote**2)
    t = a.traits(*a.points(nb), a.rng.uniform(0, 6.3, nb), a.rng.gamma(2, 2, nb).clip(1, 16), a.rng.normal(0, 0.35, nb), 0.9, 0.1)
    f = np.clip(a.lignes(t, 0.07), 0, 1.6)
    x, y = a.points(int(0.012 * a.cote**2) + 2)
    g = np.clip(a.filtre(a.semer(x, y, F(1)), 0.4) * F(TAU * 0.16), 0, 1) * np.clip(F(0.7) + F(0.5) * a.bruit(0.2, 0.7), 0, 2)
    m = np.minimum(f + F(0.6) * g, 1.4)
    return dict(h=F(0.05) * f + F(0.1) * g, r=F(0.12) * m, c=a.couleur((m, a.ton(a.u(0.3, 0.8), 0.05))), s=F(-0.2) * np.minimum(m, 1), periode=3)


@_famille("etat", "tissu", "fils tirés")
def fils_tires(a):
    a.grille(a.u(60, 100))
    nb = int(a.u(9, 24))
    axe = a.rng.integers(0, 2, nb)
    x, y = a.points(nb)
    L = a.rng.uniform(8, 50, nb)
    t = a.traits(x, y, axe * np.pi / 2, L, 0, 0.01, 0.25)
    fil, fronce = a.lignes(t, 0.16, 0.9)
    fil, fronce = np.minimum(fil, 1.3), np.minimum(fronce, 1.2)
    v = np.where(a.filtre(a.semer(*(p[axe == 1] for p in t)), 1.0) > a.filtre(a.semer(*(p[axe == 0] for p in t)), 1.0), a.bruit(0.5, 2, 0, fil=1.4, axe=1), a.bruit(0.5, 2, 0, fil=1.4, axe=0))
    k = a.rng.random(nb) < 0.55  # une boucle ou un bout de fil sort au milieu de la ligne
    mx, my = x + np.cos(axe * np.pi / 2) * L / 2, y + np.sin(axe * np.pi / 2) * L / 2
    m = int(k.sum())
    boucle = a.lignes(a.traits(mx[k], my[k], a.rng.uniform(0, 6.3, m), a.rng.uniform(2, 7, m), a.rng.choice([-1, 1], m) * a.rng.uniform(0.5, 1.6, m), 0.3, 0.05), 0.15) if m else 0 * fil
    boucle = np.minimum(boucle, 1.3)
    return dict(h=F(0.13) * fil + F(0.03) * v * fronce - F(0.08) * fronce + F(0.35) * boucle, r=F(0.05) * v * fronce, c=a.couleur((fil, a.u(-0.15, 0.2)), (boucle, 0.15), (fronce * v, 0.05)), periode=20, creux=0.3)


@_famille("etat", "tissu cuir papier plastique bois", "délavage")
def delavage(a):
    a.grille(a.u(90, 140))
    q = a.bruit(8, 60, 1.2) + F(0.45) * a.bruit(1.5, 10, 0.6, fil=a.u(5, 14), axe=a.un(0, 1)) + F(0.12) * a.bruit(0.3, 1.5)
    m = _marche(q, -2.0, 2.6)
    return dict(h=F(0.003) * a.bruit(0.4, 1.5) * m, r=F(a.u(0.05, 0.15)) * m, c=a.couleur((m, a.ton(a.u(0.3, 0.7), a.u(0.0, 0.05)))), periode=20)


@_famille("etat", "bois plastique ceramique cuir", "craquelures de vernis")
def craquelure_vernis(a):
    P = a.lu(2.5, 7)
    a.grille(np.clip(P * 14, 56, 100))
    o = a.onde(P)
    w = a.cellules(P, P * a.u(1, 2.6), gigue=1, onde=o, ond=0.13)
    v = a.cellules(P * 0.45, P * 0.6, gigue=1, onde=o, ond=0.13)
    q = _marche(a.bruit(12, 60, 1), -1.4, 0.6)
    l = F(a.u(0.14, 0.26) / w.pu)
    d = w.f2 - w.f1
    f = np.maximum(np.exp(-((d / l) ** 2)) * _marche(q, 0.05, 0.5), F(0.6) * _marche(q, 0.5, 1) * np.exp(-(((v.f2 - v.f1) / (l * F(2))) ** 2)))
    tuile = np.exp(-(((d - 2 * l) / (2 * l)) ** 2)) * q
    return dict(h=F(-0.06) * f + F(0.03) * tuile, r=F(0.35) * f + F(0.12) * q, c=a.couleur((f, a.ton(a.u(-0.6, -0.15), 0.1)), (q, 0.05)), periode=P, creux=0.3)


@_famille("etat", "metal plastique ceramique cuir caoutchouc", "gouttelettes")
def gouttelettes(a):
    a.grille(a.u(50, 80))
    nb = int(a.u(0.05, 0.15) * a.cote**2)
    x, y = a.points(nb)
    R = a.rng.lognormal(np.log(a.u(0.4, 0.8)), 0.55, nb).clip(0.2, 3.2)
    e, al = a.rng.uniform(0.85, 1.15, nb), a.u(0.28, 0.5)
    b = a.tampons(x, y, 1.12 * R, lambda k, dx, dy: F(al * R[k]) * np.clip(1 - (dx * dx * F(e[k]) + dy * dy / F(e[k])) / F(R[k] ** 2), 0, 1) ** F(0.75))
    t = _marche(b, 0.0, 0.03)
    return dict(h=b, r=F(-a.u(0.6, 1.1)) * t, c=a.couleur((t, a.u(-0.2, -0.02))), periode=2, creux=0.05)


@_famille("etat", "metal ceramique plastique pierre", "calcaire")
def calcaire(a):
    a.grille(a.u(60, 100))
    q = a.bruit(5, 35, 0.9) + F(0.4) * a.bruit(0.6, 4, 0.5)
    g = a.bruit(0.2, 0.9, 0.2)
    m = np.clip(_marche(q + F(0.3) * g, 0.3, 2.0) * np.clip(F(0.8) + F(0.35) * g, 0, 1.5), 0, 1)
    nb = int(0.006 * a.cote**2) + 2
    x, y = a.points(nb)
    R = a.rng.uniform(1, 6, nb)
    an = a.tampons(x, y, 1.2 * R, lambda k, dx, dy: np.exp(-(((np.hypot(dx, dy) - F(0.9 * R[k])) / F(0.3)) ** 2)) * F(0.6))
    m = np.maximum(m, an * np.clip(F(0.8) + F(0.5) * g, 0, 1.4))
    return dict(h=F(0.008) * m * (1 + F(0.2) * g), r=F(a.u(0.6, 1.0)) * m, c=a.couleur((m, a.ton(a.u(0.15, 0.5), 0.02))), s=F(-a.u(0.4, 0.9)) * np.minimum(m, 1), periode=8, creux=0.1)


@_famille("etat", "metal plastique bois", "marques d'outil")
def marques_outil(a):
    a.grille(a.u(60, 100))
    g = int(a.u(9, 22))
    X, Y, q, L = [], [], [], []
    for x0, y0 in a.points(g).T:  # empreinte de mors ou de broutement : petits coups parallèles et réguliers
        k, pas, d, l = a.rng.integers(4, 15), a.u(0.7, 1.8), a.u(0, 6.3), a.u(2, 9)
        o = np.arange(k) * pas + a.rng.normal(0, 0.05 * pas, k)
        X += list(x0 + np.cos(d) * o)
        Y += list(y0 + np.sin(d) * o)
        q += [d + np.pi / 2] * k
        L += list(l * a.rng.uniform(0.75, 1.1, k))
    t = a.traits(np.array(X), np.array(Y), np.array(q) + a.rng.normal(0, 0.03, len(X)), np.array(L), a.u(-0.05, 0.05), 0.0, 0.25)
    t = (*t[:2], t[2] * a.rng.uniform(0.5, 1.1, (len(X), 1)).astype(F))
    l = a.u(0.25, 0.5)
    h, m = _rayer(a, t, l, a.u(0.2, 0.34) * l, 0.4)
    return dict(h=h, r=F(a.un(-0.3, 0.3)) * m, c=a.couleur((m, a.u(-0.15, 0.15))), periode=1.2, creux=0.15)


@_famille("etat", DUR + " papier", "éraflures")
def eraflures(a):
    a.grille(a.u(60, 100))
    g = int(a.u(8, 18))
    x, y, q, L = [], [], [], []
    for x0, y0 in a.points(g).T:  # frottement : une plage de très fins traits presque parallèles
        k, d, w, l = int(a.u(40, 110)), a.u(0, 6.3), a.u(1.5, 6), a.u(5, 24)
        o, e = a.rng.normal(0, w / 2, k), a.rng.normal(0, l / 5, k)
        x += list(x0 - np.sin(d) * o + np.cos(d) * e)
        y += list(y0 + np.cos(d) * o + np.sin(d) * e)
        q += list(d + a.rng.normal(0, 0.05, k))
        L += list(l * a.rng.uniform(0.2, 1, k))
    t = a.traits(np.array(x), np.array(y), np.array(q), np.array(L), a.rng.normal(0, 0.008, len(x)), 0.05, 0.35)
    t = (*t[:2], t[2] * a.rng.uniform(0.2, 1, (len(x), 1)).astype(F))
    h, m = _rayer(a, t, 0.13, a.u(0.02, 0.045), 0.3)
    m = np.minimum(m, 1.4)
    return dict(h=h, r=F(a.u(0.25, 0.5) * a.un(1, 1, -1)) * m, c=a.couleur((m, a.u(0.05, 0.35) * a.un(1, 1, -1))), periode=6)


@_famille("etat", "metal plastique ceramique", "traces d'essuyage")
def essuyage(a):
    a.grille(a.u(80, 130))
    nb = int(a.u(8, 16))
    L = a.rng.uniform(60, 150, nb)
    t = a.traits(*a.points(nb), a.rng.uniform(0, 6.3, nb), L, a.rng.choice([-1, 1], nb) * a.rng.uniform(0.008, 0.035, nb), 0, 0.2)
    m = 0
    for o in np.linspace(-1, 1, 15):  # chaque passage du chiffon laisse des filets concentriques
        dx, dy = np.gradient(t[0], axis=1), np.gradient(t[1], axis=1)
        nrm = np.hypot(dx, dy) + 1e-9
        w = a.u(4, 7) * o + a.rng.normal(0, 0.2, (nb, 1))
        m = m + a.semer(t[0] - dy / nrm * w, t[1] + dx / nrm * w, t[2] * a.rng.uniform(0, 1, (nb, 1)) ** 1.5)
    l = a.filtre(m, 0.2) * F(0.2 * np.sqrt(2 * np.pi))
    l = np.clip(l * np.clip(1 + F(0.5) * a.bruit(2, 15, 0.6), 0, 2), 0, 1.2)
    return dict(h=F(0.0015) * l, r=F(a.u(0.25, 0.45) * a.un(1, 1, -1)) * l, c=a.couleur((l, 0.03)), s=F(-a.u(0.05, 0.25)) * np.minimum(l, 1), periode=3)


# ------------------------------------------------------------------------------------------------------------------------------------------- contrôle


# Aperçu : (rugosité, F0, albédo, métal) d'un support plausible par substance
SUPPORT = dict(metal=(0.32, (0.26, 0.255, 0.25), 0.0, True), plastique=(0.35, 0.04, 0.35, False), caoutchouc=(0.6, 0.04, 0.12, False), cuir=(0.42, 0.04, 0.2, False),
               tissu=(0.8, 0.04, 0.35, False), bois=(0.5, 0.04, 0.35, False), papier=(0.75, 0.04, 0.6, False), ceramique=(0.2, 0.05, 0.55, False),
               pierre=(0.55, 0.04, 0.4, False), mousse=(0.85, 0.04, 0.4, False))


def principal():
    """python -m labo.sim2.reliefs <dossier> [--graine 0] [--noms a,b] [--fiches] : planches de 12 familles sous 3 LED, ou contrôle chiffré sur 5 graines."""
    import argparse
    import time
    from pathlib import Path

    from PIL import Image, ImageDraw

    from labo.sim2.tuile import apercu, fiche

    p = argparse.ArgumentParser()
    p.add_argument("dossier", type=Path)
    p.add_argument("--graine", type=int, default=0)
    p.add_argument("--noms", default="")
    p.add_argument("--agrandir", type=int, default=1)
    p.add_argument("--fiches", action="store_true")
    a = p.parse_args()
    a.dossier.mkdir(parents=True, exist_ok=True)
    noms = a.noms.split(",") if a.noms else list(NOMS)
    if a.fiches:
        print(f"{'famille':22} {'genre':7} {'cote':>11} {'periode':>11} {'pente':>13} {'vue 0,3':>13} {'brill.':>6} {'coul.':>6} {'voile':>6} {'raccord':>7} {'s':>5}")
        for nom in noms:
            t0 = time.process_time()
            ts = [fabriquer(nom, g) for g in range(5)]
            dt = (time.process_time() - t0) / 5
            fs, pire = [fiche(t.verifier()) for t in ts], max(raccord(t) for t in ts)
            e = lambda c, f="{:.2f}": "-".join(f.format(q([d.get(c, 0) for d in fs])) for q in (min, max))
            m = lambda c: f"{np.mean([d.get(c, 0) for d in fs]):.2f}"
            print(f"{nom:22} {NOMS[nom][0]:7} {e('cote', '{:.0f}'):>11} {e('periode', '{:.1f}'):>11} {e('pente'):>13} {e('pente_vue'):>13} {m('brillance_vue'):>6} {m('couleur_vue'):>6} "
                  f"{m('voile_vu'):>6} {pire:7.2f} {dt:5.2f}", flush=True)
        return
    for k in range(0, len(noms), 12):
        lot, c = noms[k : k + 12], 160 * a.agrandir
        im = Image.new("RGB", (3 * (3 * c + 8), -(-len(lot) // 3) * (c + 16)), (255, 255, 255))
        d = ImageDraw.Draw(im)
        for q, nom in enumerate(lot):
            t = fabriquer(nom, a.graine)
            ru, f0, al, me = SUPPORT[t.sur[a.graine % len(t.sur)] if t.genre == "etat" else t.sur[0]]
            x, y = q % 3 * (3 * c + 8), q // 3 * (c + 16)
            for j, v in enumerate(apercu(t, rugosite=ru, f0=f0, albedo=al, metal=me, agrandir=a.agrandir)):
                im.paste(Image.fromarray((v * 255).astype(np.uint8)), (x + j * c, y + 14))
            d.text((x + 2, y + 1), f"{nom} g{a.graine} ({t.sur[a.graine % len(t.sur)] if t.genre == 'etat' else t.sur[0]}) cote {t.cote:.0f} per {t.periode:.1f}", fill=(0, 0, 0))
        im.save(a.dossier / f"planche{'_' + a.noms.split(',')[0] if a.noms else ''}_{k // 12:02d}_g{a.graine}.png")


def raccord(t):
    """Saut au bord de la tuile sur le plus grand saut entre deux lignes voisines à l'intérieur, pire des deux axes et des cartes. Au-dessus de 1, le raccord se voit."""
    pire = 0
    for x in (t.h, t.r, t.c, t.s):
        if x is None:
            continue
        for q in (x, x.swapaxes(0, 1)):
            d = np.abs(np.diff(q, axis=0)).reshape(len(q) - 1, -1).mean(1)
            pire = max(pire, float(np.abs(q[0] - q[-1]).mean() / (d.max() + 1e-9)))
    return pire


if __name__ == "__main__":
    principal()
