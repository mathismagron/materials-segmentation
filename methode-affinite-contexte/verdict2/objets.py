"""Briques des objets assemblés du second verdict gelé. Longueurs en mm, axe z vers le haut.

Un objet est une réunion de solides fermés, calculée par manifold3d. La réunion ne garde que la surface visible de
dehors ou depuis une cavité : aucune face cachée entre deux pièces. Chaque triangle garde la pièce dont il vient, donc
sa matière et sa couleur. Une zone (un solide de découpe) change ensuite la matière ou la couleur de la surface qu'elle
contient, avec une frontière exacte le long d'arêtes du maillage.

Les normales d'ombrage sont calculées sur chaque solide simple, avant tout calcul booléen, puis interpolées. Un petit
triangle de découpe ne peut donc pas les fausser.
"""

from dataclasses import dataclass, field

import numpy as np
import shapely
import trimesh
from manifold3d import CrossSection, Error, Manifold, Mesh64, OpType
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

import formes as fo
from banc.relief import normales_sommets, normer, rampe

ANGLE_VIF = 38.0


def poids_plans(v, f):
    """Aire de la facette plane qui contient chaque triangle. Une grande face plane garde ainsi sa normale exacte au
    raccord avec un arrondi."""
    m = trimesh.Trimesh(v, f, process=False)
    plats = m.face_adjacency[m.face_adjacency_angles < 1e-3]
    n = len(f)
    groupe = connected_components(
        coo_matrix((np.ones(len(plats)), (plats[:, 0], plats[:, 1])), (n, n)), directed=False
    )[1]
    return np.bincount(groupe, fo.aires(v, f))[groupe]


def solide(props, f):
    """Solide fermé à partir de sommets (position, normale) et de faces. Les sommets confondus sont recousus."""
    maille = Mesh64(
        np.ascontiguousarray(props, float),
        np.ascontiguousarray(f, np.uint64),
        run_index=np.array([0, 3 * len(f)], np.uint64),
        run_original_id=np.array([Manifold.reserve_ids(1)], np.uint32),
    ).merge()
    m = Manifold(maille)
    if m.status() != Error.NoError or m.is_empty():
        raise ValueError(f"solide refusé : {m.status()}")
    return m


def nu(m):
    return m.num_prop() == 0


def habiller(m):
    """Ajoute à un solide simple ses normales d'ombrage, avec des arêtes vives au-delà de ANGLE_VIF degrés."""
    if not nu(m):
        return m
    g = m.to_mesh64()
    v, f = np.array(g.vert_properties[:, :3]), np.array(g.tri_verts, int)
    poids = poids_plans(v, f)
    source, f = fo.separer_aretes(v, f, ANGLE_VIF)
    v = v[source]
    n_face = normer(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])) * poids[:, None]
    n = np.zeros_like(v)
    for c in range(3):
        np.add.at(n, f[:, c], n_face)
    return solide(np.c_[v, normer(n)], f)


def triangles(m):
    """Sommets (position, normale tournée vers dehors), faces et identifiant de la pièce d'origine de chaque face."""
    g = m.to_mesh64()
    props, f = np.array(g.vert_properties), np.array(g.tri_verts, int)
    bornes = np.array(g.run_index, int) // 3
    origine = np.repeat(np.array(g.run_original_id, int), np.diff(bornes))
    for i in range(len(bornes) - 1):
        if g.backside(i):
            s = np.unique(f[bornes[i] : bornes[i + 1]])
            props[s, 3:6] *= -1
    return props, f, origine


def figer(m):
    """Solide composé rendu comme une seule pièce, normales remises vers dehors."""
    props, f, _ = triangles(habiller(m))
    return solide(props, f)


def placer(m, axe_z=(0, 0, 1), axe_x=None, origine=(0, 0, 0)):
    """Tourne et déplace une pièce : son axe z va sur `axe_z`, son axe x au plus près de `axe_x`."""
    z = normer(np.asarray(axe_z, float))
    if axe_x is None:
        axe_x = [1.0, 0, 0] if abs(z[0]) < 0.9 else [0, 1.0, 0]
    x = np.asarray(axe_x, float)
    x = normer(x - (x @ z) * z)
    r = np.stack([x, np.cross(z, x), z], 1)
    if nu(m):
        return m.transform(np.c_[r, np.asarray(origine, float)])
    props, f, _ = triangles(m)
    return solide(np.c_[props[:, :3] @ r.T + origine, props[:, 3:6] @ r.T], f)


def reunir(*pieces):
    return figer(Manifold.batch_boolean([habiller(p) for p in pieces], OpType.Add))


def moins(piece, *outils):
    return figer(Manifold.batch_boolean([habiller(p) for p in (piece, *outils)], OpType.Subtract))


# Solides simples


def section(polygone):
    polygones = polygone.geoms if hasattr(polygone, "geoms") else [polygone]
    contours = []
    for p in polygones:
        p = shapely.geometry.polygon.orient(p)
        contours += [np.asarray(c.coords)[:-1] for c in (p.exterior, *p.interiors)]
    return CrossSection(contours)


def revolution(profil, n=144):
    """Solide de révolution. `profil` : contour fermé en (r, z)."""
    return Manifold.revolve(section(shapely.Polygon(profil)), n)


def galet(rayon, hauteur, bas=0.0, haut=1.0, n=144, cran=9):
    """Cylindre posé en z = 0, aux arêtes arrondies de rayons `bas` et `haut`."""
    p = [[[0, 0]]]
    p.append(fo.conge((rayon - bas, bas), bas, -90, 0, cran) if bas else [[rayon, 0]])
    p.append(fo.conge((rayon - haut, hauteur - haut), haut, 0, 90, cran) if haut else [[rayon, hauteur]])
    p.append([[0, hauteur]])
    return revolution(np.vstack(p), n)


def anneau(rayon, r, n=160, m=28):
    """Tore d'axe z centré à l'origine."""
    t = np.linspace(0, 2 * np.pi, m, endpoint=False)
    return revolution(np.c_[rayon + r * np.cos(t), r * np.sin(t)], n)


def bloc(lx, ly, h, coin, bas=1.0, haut=2.0):
    """Boîte posée en z = 0, coins verticaux de rayon `coin`, arêtes du bas et du haut arrondies."""
    g = galet(coin, h, bas, haut, 64)
    return Manifold.batch_hull(
        [g.translate((sx * (lx / 2 - coin), sy * (ly / 2 - coin), 0)) for sx in (-1, 1) for sy in (-1, 1)]
    )


def boule(rayon, n=128):
    t = np.linspace(-np.pi / 2, np.pi / 2, n // 2)
    p = rayon * np.c_[np.cos(t), np.sin(t)]
    p[[0, -1], 0] = 0
    return revolution(p, n)


def boudin(chemin, rayon, n=28, ferme=False, bouts=True):
    """Tige ronde le long d'une courbe, bouts en demi-sphère. `rayon` peut varier le long de la courbe."""
    c = np.asarray(chemin, float)
    r = np.broadcast_to(np.asarray(rayon, float), len(c))
    if ferme:
        t = normer(np.roll(c, -1, 0) - np.roll(c, 1, 0))
    else:
        if bouts:
            a = np.radians(np.linspace(0, 80, 7))[::-1]
            d0, d1 = normer(c[1] - c[0]), normer(c[-1] - c[-2])
            c = np.vstack(
                [c[0] - r[0] * np.sin(a)[:, None] * d0, c[1:-1], c[-1] + r[-1] * np.sin(a[::-1])[:, None] * d1]
            )
            r = np.concatenate([r[0] * np.cos(a), r[1:-1], r[-1] * np.cos(a[::-1])])
        t = normer(np.gradient(c, axis=0))
    e = np.zeros_like(c)
    e[0] = normer(np.cross(t[0], [0, 0, 1.0] if abs(t[0, 2]) < 0.9 else [1.0, 0, 0]))
    for i in range(1, len(c)):
        e[i] = normer(e[i - 1] - (e[i - 1] @ t[i]) * t[i])
    if ferme:
        fin = normer(e[-1] - (e[-1] @ t[0]) * t[0])
        ecart = np.arctan2(np.cross(fin, e[0]) @ t[0], fin @ e[0])
        a = ecart * np.arange(len(c)) / len(c)
        e = np.cos(a)[:, None] * e + np.sin(a)[:, None] * np.cross(t, e)
    b = np.cross(t, e)
    s = fo.cercle(n)
    anneaux = c[:, None] + r[:, None, None] * (s[None, :, :1] * e[:, None] + s[None, :, 1:] * b[:, None])
    forme = fo.coque(anneaux, boucle=True) if ferme else fo.coque(anneaux, c[0], c[-1])
    return solide(forme.v, forme.f)


def tige(p0, p1, rayon, n=28, bouts=True):
    return boudin(np.linspace(p0, p1, 5), rayon, n, bouts=bouts)


def tourne(profil, contour, fond, sommet):
    """Solide fermé dont la section est `contour`, mise à l'échelle le long d'un profil (échelle, z)."""
    forme = fo.coque(fo.tourner(profil, contour), [0, 0, fond], [0, 0, sommet])
    return solide(forme.v, forme.f)


def nappe(lx, ly, hauteur, bombe, pas):
    """Pavé dont le dessus est une grille régulière légèrement bombée, pour porter un relief."""
    x, y = (np.linspace(-c / 2, c / 2, int(np.ceil(c / pas)) + 1) for c in (lx, ly))
    gx, gy = np.meshgrid(x, y, indexing="ij")
    z = hauteur + bombe * (1 - ((2 * gx / lx) ** 2 + (2 * gy / ly) ** 2) / 2)
    haut = np.stack([gx, gy, z], -1).reshape(-1, 3)
    n, m = len(x), len(y)
    i, j = (k.ravel() for k in np.meshgrid(np.arange(n - 1), np.arange(m - 1), indexing="ij"))
    a, b, c, d = i * m + j, (i + 1) * m + j, (i + 1) * m + j + 1, i * m + j + 1
    dessus = np.vstack([np.c_[a, b, c], np.c_[a, c, d]])
    tour = np.concatenate(
        [np.arange(n) * m, (n - 1) * m + np.arange(1, m), np.arange(n - 2, -1, -1) * m + m - 1, np.arange(m - 2, 0, -1)]
    )
    suivant = np.roll(tour, -1)
    t = n * m
    cote = np.vstack([np.c_[tour, tour + t, suivant + t], np.c_[tour, suivant + t, suivant]])
    return solide(np.vstack([haut, haut * [1, 1, 0]]), np.vstack([dessus, dessus[:, ::-1] + t, cote]))


def dents(contour):
    """Contours d'un polygone : dehors puis trous, tous dans le sens direct."""
    p = shapely.geometry.polygon.orient(contour)
    return [np.asarray(p.exterior.coords)[:-1], *(np.asarray(c.coords)[:-1][::-1] for c in p.interiors)]


def plaque(polygone, epaisseur, biseau=0.4, pas=0.8, cran=5):
    """Plaque posée en z = 0, de contour quelconque et trouée, arête du haut arrondie de rayon `biseau`."""
    if hasattr(polygone, "geoms"):
        return reunir(*(plaque(p, epaisseur, biseau, pas, cran) for p in polygone.geoms))
    r = 1.3 * biseau
    p = polygone.buffer(-r).buffer(2 * r).buffer(-r)
    if hasattr(p, "geoms"):
        p = max(p.geoms, key=lambda x: x.area)
    v, f, compte, bas, haut = [], [], 0, [], []
    a = np.linspace(0, np.pi / 2, cran)
    for i, c in enumerate(dents(p)):
        c, tour = fo.reechantillonner(c, max(16, int(np.ceil(shapely.LinearRing(c).length / pas))))
        t = normer(np.roll(c, -1, 0) - np.roll(c, 1, 0))
        dedans = np.c_[-t[:, 1], t[:, 0]] * (1 if i == 0 else -1)
        retrait = np.r_[0, biseau * (1 - np.cos(a))]
        z = np.r_[0, epaisseur - biseau + biseau * np.sin(a)]
        anneaux = np.stack([np.c_[c + x * dedans, np.full(len(c), y)] for x, y in zip(retrait, z)])
        mur = fo.coque(anneaux)
        sens = mur.f if i == 0 else mur.f[:, ::-1]
        v.append(mur.v)
        f.append(sens + compte)
        compte += len(mur.v)
        bas.append(anneaux[0, :, :2])
        haut.append(anneaux[-1, :, :2])
    for contours, z, retourner in ((bas, 0.0, True), (haut, epaisseur, False)):
        plan = fo.plan_perce(contours[0], contours[1:], z)
        v.append(plan.v)
        f.append((plan.f[:, ::-1] if retourner else plan.f) + compte)
        compte += len(plan.v)
    # Les deux faces planes gardent leur normale exacte, l'arrondi se raccorde à elles.
    props, f, _ = triangles(habiller(solide(np.vstack(v), np.vstack(f))))
    for z, sens in ((0.0, -1), (epaisseur, 1)):
        plat = (np.abs(props[:, 2] - z) < 1e-6) & (sens * props[:, 5] > np.cos(np.radians(ANGLE_VIF)))
        props[plat, 3:6] = [0, 0, sens]
    return solide(props, f)


def prisme(polygone, hauteur):
    return Manifold.extrude(section(polygone), hauteur)


def texte(mot, capitale, graisse="bold"):
    """Polygone d'un mot, hauteur des capitales donnée, centré à l'origine."""
    chemin = TextPath((0, 0), mot, size=100, prop=FontProperties(family="DejaVu Sans", weight=graisse))
    p = shapely.Polygon()
    for c in chemin.to_polygons():
        if len(c) > 3:
            p = p.symmetric_difference(shapely.Polygon(c).buffer(0))
    x0, y0, x1, y1 = p.bounds
    p = shapely.affinity.translate(p, -(x0 + x1) / 2, -(y0 + y1) / 2)
    return shapely.affinity.scale(p, *2 * [capitale / 72.9], origin=(0, 0))


def vis(rayon, hauteur, fente, croix=True):
    """Tête de vis bombée posée en z = 0, à fente ou cruciforme."""
    t = np.linspace(0, np.pi / 2, 14)
    dome = revolution(np.vstack([[0, -1.0], [rayon, -1.0], np.c_[rayon * np.cos(t), hauteur * np.sin(t)]]), 56)
    barre = Manifold.cube((1.5 * rayon, fente, 2 * hauteur), True).translate((0, 0, 1.45 * hauteur))
    outils = [barre, barre.rotate((0, 0, 90))] if croix else [barre]
    return moins(dome, *outils)


# Assemblage


@dataclass
class Zone:
    solide: Manifold
    matiere: int | None
    couleur: object
    pieces: tuple | None


@dataclass
class Atelier:
    """Pièces réunies, puis zones appliquées dans l'ordre. Une zone peut ne viser que certaines pièces."""

    pieces: list = field(default_factory=list)
    fiches: dict = field(default_factory=dict)
    zones: list = field(default_factory=list)

    def ajouter(self, m, matiere, couleur, nom=None):
        p = figer(m).as_original()
        self.fiches[p.original_id()] = (len(self.fiches), nom, matiere, np.asarray(couleur, float))
        self.pieces.append(p)

    def zone(self, m, matiere=None, couleur=None, pieces=None):
        self.zones.append(Zone(habiller(m).as_original(), matiere, couleur, pieces))

    def rendre(self, affiner=None):
        """Surface finale. `affiner` : longueur d'arête maximale, pour porter une rugosité qui varie."""
        regions = [(Manifold.batch_boolean(self.pieces, OpType.Add), [])]
        for i, z in enumerate(self.zones):
            suite = []
            for m, dedans in regions:
                a, b = m.split(z.solide)
                suite += [(x, y) for x, y in ((a, [*dedans, i]), (b, dedans)) if not x.is_empty()]
            regions = suite
        morceaux = []
        for m, dedans in regions:
            props, f, origine = triangles(m.refine_to_length(affiner) if affiner else m)
            matiere, couleur, piece = self.etiqueter(origine, dedans)
            garde = piece >= 0
            morceaux.append((props, f[garde], matiere[garde], couleur[garde], piece[garde]))
        return assembler(morceaux)

    def etiqueter(self, origine, dedans):
        matiere, piece = np.full(len(origine), -1), np.full(len(origine), -1)
        couleur = np.zeros((len(origine), 3))
        for o in np.unique(origine):
            if o not in self.fiches:
                continue
            rang, nom, m, c = self.fiches[o]
            for i in dedans:
                z = self.zones[i]
                if z.pieces is None or nom in z.pieces:
                    m = m if z.matiere is None else z.matiere
                    c = c if z.couleur is None else np.asarray(z.couleur, float)
            s = origine == o
            matiere[s], couleur[s], piece[s] = m, c, rang
        return matiere, couleur, piece


@dataclass
class Surface:
    v: np.ndarray
    n: np.ndarray
    f: np.ndarray
    matiere: np.ndarray
    couleur: np.ndarray
    piece: np.ndarray


def assembler(morceaux):
    v, f, compte = [], [], 0
    for props, faces, *_ in morceaux:
        v.append(props)
        f.append(faces + compte)
        compte += len(props)
    v, f = np.vstack(v), np.vstack(f)
    matiere, couleur, piece = (np.concatenate([m[i] for m in morceaux]) for i in (2, 3, 4))
    garde = fo.aires(v[:, :3], f) > 1e-7
    f, matiere, couleur, piece = f[garde], matiere[garde], couleur[garde], piece[garde]
    utiles, f = np.unique(f, return_inverse=True)
    v = v[utiles]
    return Surface(v[:, :3], normer(v[:, 3:6]), f.reshape(-1, 3), matiere, couleur, piece)


def mettre_en_relief(s, matiere, hauteur, largeur_rampe=1.2):
    """Déplace la surface d'une matière selon ses normales. `hauteur(p)` donne le relief en chaque point, ramené à zéro
    au bord de la matière. Renvoie (sommets déplacés, normales), mêmes faces. Les rares faces que le déplacement écrase
    sont retirées de `s`."""
    fs = s.f[s.matiere == matiere]
    ids, g = np.unique(fs, return_inverse=True)
    g = g.reshape(-1, 3)
    p, n = s.v[ids], s.n[ids]
    # Sommets confondus : un seul déplacement, une seule normale.
    cle = np.round(np.c_[p, 20 * n] / 1e-4).astype(np.int64)
    _, premier, commun = np.unique(cle, axis=0, return_index=True, return_inverse=True)
    commun = commun.ravel()
    g = commun[g]
    p, n = p[premier], n[premier]
    e = np.sort(np.vstack([g[:, [0, 1]], g[:, [1, 2]], g[:, [2, 0]]]), axis=1)
    uniques, nombre = np.unique(e, axis=0, return_counts=True)
    bord = p[np.unique(uniques[nombre == 1])]
    distance = cKDTree(bord).query(p)[0] if len(bord) else np.full(len(p), np.inf)
    h = hauteur(p) * rampe(distance, largeur_rampe)
    exact = p + h[:, None] * n
    normales = np.where((distance > 1e-6)[:, None], normales_sommets(exact, g), n)
    retournees = (normales * n).sum(1) < 0
    normales[retournees] = n[retournees]
    v, nv = s.v.copy(), s.n.copy()
    v[ids], nv[ids] = exact[commun], normales[commun]
    garde = fo.aires(v, s.f) > 1e-7
    s.f, s.matiere, s.couleur, s.piece = s.f[garde], s.matiere[garde], s.couleur[garde], s.piece[garde]
    return v, normer(nv)
