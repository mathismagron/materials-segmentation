"""Relief fin des scènes réalistes, calculé une fois en numpy avant le rendu.

La géométrie déplacée est donc la même aux 84 poses, et le maillage exact s'exporte tel quel dans `verite/`.
Fonctions : soudure des sommets, subdivision conforme (chaque face en 4, sans sommet pendant) avec lissage de Phong,
champs de hauteur (toile, relief isotrope de même spectre radial, carte EXR), pente quadratique moyenne.
Les longueurs sont en mm.
"""

import numpy as np


def normer(v):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n > 0, n, 1)


def souder(v, f, tolerance=1e-5):
    """Fusionne les sommets confondus à `tolerance` près (coutures d'UV d'un glTF). Renvoie (v, f, ancien -> nouveau)."""
    cle = np.round(v / tolerance).astype(np.int64)
    _, premier, nouveau = np.unique(cle, axis=0, return_index=True, return_inverse=True)
    nouveau = nouveau.ravel()
    return v[premier], nouveau[f], nouveau


def normales_sommets(v, f):
    """Normales des sommets, moyenne des normales des faces pondérée par leur aire."""
    n_faces = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    n = np.zeros_like(v)
    for c in range(3):
        np.add.at(n, f[:, c], n_faces)
    return normer(n)


def aretes(f):
    """Arêtes uniques et, pour chaque face, l'indice de ses arêtes (0-1, 1-2, 2-0)."""
    a = np.stack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]], 1).reshape(-1, 2)
    a = np.sort(a, 1).astype(np.int64)
    n = int(a.max()) + 1
    uniques, inverse = np.unique(a[:, 0] * n + a[:, 1], return_inverse=True)
    return np.stack([uniques // n, uniques % n], 1), inverse.reshape(-1, 3)


def subdiviser(v, f, normales=None, uv=None, alpha=0.75):
    """Une passe de subdivision conforme : chaque face en 4, le milieu de chaque arête partagé par ses deux faces.

    Avec `normales` (une par sommet), le milieu est déplacé par la tessellation de Phong (Boubekeur et Alexa 2008,
    facteur `alpha`) : la surface s'arrondit au lieu de garder les facettes du maillage d'origine. `uv` : une
    coordonnée par coin de face (forme [F, 3, 2]), interpolée au milieu de chaque arête dans chaque face, ce qui garde
    les coutures. La face i devient les faces 4i à 4i + 3 : un attribut par face se recopie par np.repeat(a, 4, 0).
    Renvoie (v, f, normales, uv)."""
    e, ef = aretes(f)
    a, b = v[e[:, 0]], v[e[:, 1]]
    m = (a + b) / 2
    nv = None
    if normales is not None:
        na, nb = normales[e[:, 0]], normales[e[:, 1]]
        pa = m - ((m - a) * na).sum(1, keepdims=True) * na
        pb = m - ((m - b) * nb).sum(1, keepdims=True) * nb
        m = (1 - alpha) * m + alpha * (pa + pb) / 2
        nv = np.vstack([normales, normer(na + nb)])
    base = len(v)
    m01, m12, m20 = (base + ef[:, i] for i in range(3))
    c0, c1, c2 = f[:, 0], f[:, 1], f[:, 2]
    nf = np.stack([np.stack([c0, m01, m20], 1), np.stack([m01, c1, m12], 1), np.stack([m20, m12, c2], 1),
                   np.stack([m01, m12, m20], 1)], 1).reshape(-1, 3)
    nuv = None
    if uv is not None:
        u0, u1, u2 = uv[:, 0], uv[:, 1], uv[:, 2]
        u01, u12, u20 = (u0 + u1) / 2, (u1 + u2) / 2, (u2 + u0) / 2
        nuv = np.stack([np.stack([u0, u01, u20], 1), np.stack([u01, u1, u12], 1), np.stack([u20, u12, u2], 1),
                        np.stack([u01, u12, u20], 1)], 1).reshape(-1, 3, 2)
    return np.vstack([v, m]), nf, nv, nuv


def passes_pour_arete(v, f, cible, quantile=90):
    """Nombre de passes de subdivision pour que le quantile des longueurs d'arête passe sous `cible`."""
    e, _ = aretes(f)
    longueur = np.percentile(np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1), quantile)
    return max(0, int(np.ceil(np.log2(longueur / cible))))


def uv_par_sommet(f, uv, n_sommets):
    """Une coordonnée par sommet : celle du premier coin qui le touche. Aux coutures, le motif saute mais la surface
    reste fermée, puisque la hauteur est une par sommet."""
    _, premier = np.unique(f.ravel(), return_index=True)
    sortie = np.zeros((n_sommets, 2))
    sortie[f.ravel()[premier]] = uv.reshape(-1, 2)[premier]
    return sortie


def echelle_uv(v, f, uv):
    """mm par unité d'UV, médiane sur les faces de sqrt(aire 3D / aire UV)."""
    a3 = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)
    d1, d2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    a2 = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0])
    ok = (a2 > 0) & (a3 > 0)
    return float(np.median(np.sqrt(a3[ok] / a2[ok])))


def toile(u, v, periode, hauteur, largeur_fil=0.8, ondulation=0.5):
    """Toile (armure unie) en coordonnées métriques (u, v) : fils de chaîne le long de v, de trame le long de u,
    espacés de `periode`. Un fil passe dessus, puis dessous, à chaque croisement. Section elliptique de largeur
    `largeur_fil` × période, ondulation dessus-dessous relative à l'épaisseur du fil. Hauteur crête à creux
    `hauteur`, moyenne nulle sur une maille."""
    i = np.floor(u / periode)
    j = np.floor(v / periode)
    demi = largeur_fil * periode / 2
    du = u - (i + 0.5) * periode
    dv = v - (j + 0.5) * periode
    profil_chaine = np.sqrt(np.clip(1 - (du / demi) ** 2, 0, None))
    profil_trame = np.sqrt(np.clip(1 - (dv / demi) ** 2, 0, None))
    signe_i = 1 - 2 * np.mod(i, 2)
    signe_j = 1 - 2 * np.mod(j, 2)
    centre_chaine = ondulation * signe_i * np.cos(np.pi * (v / periode - 0.5))
    centre_trame = -ondulation * signe_j * np.cos(np.pi * (u / periode - 0.5))
    fond = -(ondulation + 1.0)
    h = np.maximum.reduce([np.where(profil_chaine > 0, centre_chaine + profil_chaine, fond),
                           np.where(profil_trame > 0, centre_trame + profil_trame, fond),
                           np.full(np.shape(u), fond)])
    bas, haut = fond, ondulation + 1.0
    return (h - bas) / (haut - bas) * hauteur - hauteur / 2


def tuile(fonction, taille, n):
    """Échantillonne une fonction h(u, v) sur une tuile périodique de `taille` mm et n × n points."""
    x = (np.arange(n) + 0.5) * taille / n
    u, v = np.meshgrid(x, x, indexing="xy")
    return fonction(u, v)


def isotrope_apparie(reference, graine):
    """Champ isotrope aléatoire de même spectre radial que la tuile `reference` (périodique) : même variance de
    hauteur et même variance de pente à la discrétisation près. Seules la direction et la cohérence de phase changent.
    Phases tirées au hasard, symétrie hermitienne obtenue en prenant la partie réelle."""
    n = reference.shape[0]
    F = np.fft.fft2(reference - reference.mean())
    puissance = np.abs(F) ** 2
    k = np.fft.fftfreq(n) * n
    kx, ky = np.meshgrid(k, k, indexing="xy")
    rayon = np.hypot(kx, ky)
    anneau = np.rint(rayon).astype(int)
    moyenne = np.bincount(anneau.ravel(), puissance.ravel()) / np.maximum(np.bincount(anneau.ravel()), 1)
    hasard = np.random.default_rng(graine)
    phases = np.exp(2j * np.pi * hasard.random((n, n)))
    champ = np.real(np.fft.ifft2(np.sqrt(moyenne[anneau]) * phases))
    return champ * reference.std() / champ.std()


def echantillonner(tuile_h, taille, u, v):
    """Interpolation bilinéaire périodique d'une tuile de `taille` mm (pixel centré à (i + 0,5) taille / n)."""
    n_y, n_x = tuile_h.shape
    x = np.mod(u / taille * n_x - 0.5, n_x)
    y = np.mod(v / taille * n_y - 0.5, n_y)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    ax, ay = x - x0, y - y0
    x1, y1 = (x0 + 1) % n_x, (y0 + 1) % n_y
    return ((tuile_h[y0, x0] * (1 - ax) + tuile_h[y0, x1] * ax) * (1 - ay)
            + (tuile_h[y1, x0] * (1 - ax) + tuile_h[y1, x1] * ax) * ay)


def lire_carte(chemin):
    """Carte de hauteur EXR (premier canal), moyenne nulle, en unités de la carte."""
    import OpenEXR
    canaux = {}
    for partie in OpenEXR.File(str(chemin), separate_channels=True).parts:
        canaux.update(partie.channels)
    nom = next(c for c in ("R", "Y", "V") if c in canaux) if any(c in canaux for c in ("R", "Y", "V")) else next(iter(canaux))
    h = canaux[nom].pixels.astype(np.float64)
    return h - h.mean()


def pente_rms(v0, v1, f, selection=None):
    """Pente quadratique moyenne du relief : tan de l'angle entre la normale d'une face déplacée (v1) et celle de la
    même face avant déplacement (v0), moyenne quadratique pondérée par l'aire de base."""
    if selection is not None:
        f = f[selection]
    n0 = np.cross(v0[f[:, 1]] - v0[f[:, 0]], v0[f[:, 2]] - v0[f[:, 0]])
    n1 = np.cross(v1[f[:, 1]] - v1[f[:, 0]], v1[f[:, 2]] - v1[f[:, 0]])
    aire = np.linalg.norm(n0, axis=1)
    c = np.clip((normer(n0) * normer(n1)).sum(1), 1e-6, 1)
    tan2 = (1 - c ** 2) / c ** 2
    return float(np.sqrt((tan2 * aire).sum() / aire.sum()))


def pente_rms_tuile(tuile_h, taille):
    """Pente quadratique moyenne d'une tuile périodique, par différences centrées."""
    pas = taille / tuile_h.shape[0]
    gx = (np.roll(tuile_h, -1, 1) - np.roll(tuile_h, 1, 1)) / (2 * pas)
    gy = (np.roll(tuile_h, -1, 0) - np.roll(tuile_h, 1, 0)) / (2 * pas)
    return float(np.sqrt((gx ** 2 + gy ** 2).mean()))


def rampe(distance, largeur):
    """0 au bord, 1 à `largeur` mm du bord et au-delà, raccord lisse (smoothstep)."""
    t = np.clip(distance / largeur, 0, 1)
    return t * t * (3 - 2 * t)
