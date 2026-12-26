"""Cale les limites d'un dessin sur les vraies ruptures de la surface, sans réseau et sans apprentissage.

On garde le cœur de chaque zone dessinée (`coeurs`), puis chaque cellule restante rejoint le cœur le plus facile à atteindre en
marchant sur la surface. Un pas coûte peu dans une matière unie et cher là où la couleur ou le relief changent : la limite se pose donc
sur la rupture la plus nette entre deux cœurs (ligne de partage des eaux). Sans rupture, elle tombe à mi-chemin, comme le dessin.
"""

import numpy as np
from PIL import Image, ImageDraw

SURECHANTILLON = 3


def carte(masque, formes, noms):
    """Zone (1, 2...) de chaque pixel d'un cadre, d'après les formes d'un dessin. 0 : rien. La dernière forme recouvre les autres.

    Une forme : `{"zone": nom, "points": [[u, v], ...]}`, `{"zone": nom, "ligne": [...], "largeur": 3}` ou `{"zone": nom, "reste": true}`.
    """
    h, w = masque.shape
    e = SURECHANTILLON
    image = Image.new("L", (w * e, h * e))
    dessin = ImageDraw.Draw(image)
    for forme in formes:
        numero = noms.index(forme["zone"]) + 1
        if forme.get("reste"):
            dessin.rectangle((0, 0, image.width, image.height), fill=numero)
            continue
        points = [((x + 0.5) * e, (y + 0.5) * e) for x, y in forme.get("ligne") or forme["points"]]
        if "ligne" in forme:
            dessin.line(points, fill=numero, width=max(1, round(forme.get("largeur", 2) * e)), joint="curve")
        elif len(points) > 2:
            dessin.polygon(points, fill=numero)
    sortie = np.asarray(image.resize((w, h), Image.NEAREST)).copy()
    sortie[~masque] = 0
    return sortie


def poser(surface, dessin, noms):
    """Zone de chaque cellule d'après un dessin fait sur plusieurs poses (`{pose: formes}`). Les vues de face pèsent plus."""
    votes = np.zeros((len(noms) + 1, len(surface)), np.float32)
    for k, formes in dessin.items():
        k = int(k)
        image = carte(surface.obj.masque(k)[surface.zone(k)], formes, noms)
        ids, v, u = surface.visibles(k)
        vers = surface.obj.C[k] - surface.position[ids]
        cos = np.einsum("ij,ij->i", vers, surface.normale[ids]) / np.linalg.norm(vers, axis=1)
        dessine = image[v, u] > 0
        np.add.at(votes, (image[v, u][dessine], ids[dessine]), np.maximum(cos, 0.05)[dessine])
    return np.where(votes.max(0) > 0, votes.argmax(0), 0).astype(np.uint8)


def unanimes(dessins, minimum=2):
    """Zone des cellules que `minimum` dessins au moins disent, sans qu'aucun ne dise autre chose. 0 ailleurs."""
    dessins = np.asarray(dessins)
    zone = dessins.max(0)
    return np.where(((dessins == zone) | (dessins == 0)).all(0) & ((dessins > 0).sum(0) >= minimum), zone, 0).astype(np.uint8)


def voisines(surface, nombre=9, accord=0.0):
    """Paires de cellules voisines, chacune une seule fois. `accord` : cosinus minimal entre leurs normales."""
    from scipy.spatial import cKDTree

    b = cKDTree(surface.position).query(surface.position, k=nombre, workers=-1)[1]
    a = np.repeat(np.arange(len(surface)), nombre - 1)
    b = b[:, 1:].ravel()
    bon = np.einsum("ij,ij->i", surface.normale[a], surface.normale[b]) > accord
    a, b = a[bon], b[bon]
    cles = np.unique(np.minimum(a, b).astype(np.int64) * len(surface) + np.maximum(a, b))
    return cles // len(surface), cles % len(surface)


def _graphe(surface, liens, cout):
    from scipy.sparse import coo_matrix

    a, b = liens
    n = len(surface)
    return coo_matrix((np.concatenate([cout, cout]), (np.concatenate([a, b]), np.concatenate([b, a]))), (n, n)).tocsr()


def distance(surface, liens, depart, limite=np.inf):
    """Distance le long de la surface jusqu'à la cellule de `depart` la plus proche, et cette cellule (-1 au-delà de `limite`)."""
    from scipy.sparse.csgraph import dijkstra

    pas = np.linalg.norm(surface.position[liens[0]] - surface.position[liens[1]], axis=1) + 1e-6
    d, _, source = dijkstra(_graphe(surface, liens, pas), indices=np.flatnonzero(depart), min_only=True, return_predecessors=True, limit=limite)
    return d, np.where(np.isfinite(d), source, -1)


def coeurs(surface, liens, zone, marge):
    """`zone` sans une bande de largeur `marge` (un nombre, ou un par numéro de zone) le long de ses limites. 0 : pas de zone."""
    a, b = liens
    differe = zone[a] != zone[b]
    bord = np.zeros(len(surface), bool)
    bord[a[differe]] = bord[b[differe]] = True
    marge = np.asarray(marge, float)
    largeur = marge[zone] if marge.ndim else np.full(len(surface), float(marge))
    return np.where(distance(surface, liens, bord, largeur.max() + 1e-6)[0] > largeur, zone, 0)


def rupture(liens, traits):
    """Écart entre les deux cellules de chaque lien, chaque trait étant ramené à l'écart courant sur l'objet. NaN ignorés.

    L'écart courant se prend là où le trait varie : bloqué à un plancher sur presque tout l'objet, il serait nul, et la moindre
    différence l'emporterait sur un vrai bord.
    """
    a, b = liens
    total = np.zeros(len(a), np.float32)
    for trait in np.asarray(traits, np.float32).T:
        ecart = np.abs(trait[a] - trait[b])
        connu = np.isfinite(ecart)
        varie = ecart[connu & (ecart > 0)]
        if not len(varie):
            continue
        courant = float(np.median(varie))
        total += np.where(connu, ecart / courant, 1.0)
    return total / np.shape(traits)[1]


def ajuster(surface, liens, graines, traits, force=4.0):
    """Zone de chaque cellule d'après les cœurs `graines` (0 = à décider). 0 si aucun cœur n'est atteignable.

    Le coût d'un pas monte avec la rupture, à la puissance `force` : plus elle est grande, plus la limite colle aux bords francs.
    """
    from scipy.sparse.csgraph import dijkstra

    pas = np.linalg.norm(surface.position[liens[0]] - surface.position[liens[1]], axis=1) / max(surface.taille, 1e-9)
    cout = pas * (0.2 + np.minimum(rupture(liens, traits), 12.0) ** (force / 2)) + 1e-6
    depart = np.flatnonzero(graines)
    d, _, source = dijkstra(_graphe(surface, liens, cout), indices=depart, min_only=True, return_predecessors=True)
    return np.where(np.isfinite(d), graines[np.maximum(source, 0)], 0)


def marche(surface, liens, zone, dessous, dessus, rayon=2.6, points=300):
    """Hauteur dont la zone `dessus` dépasse la zone `dessous` le long de leur limite : médiane et part des points où elle dépasse.

    À chaque point, la surface est décrite par une forme courbe commune plus une marche. Une pièce rapportée donne une marche positive
    partout. Un même tissu qui change de couleur ou de motif n'en donne aucune. Unités du maillage. `None` si le contact est trop court.
    """
    from scipy.spatial import cKDTree

    a, b = liens
    contact = ((zone[a] == dessous) & (zone[b] == dessus)) | ((zone[a] == dessus) & (zone[b] == dessous))
    bord = np.random.default_rng(0).permutation(np.unique(a[contact]))[:points]
    position = surface.position.astype(float)
    arbre, marches = cKDTree(position), []
    for c in bord:
        v = np.array(arbre.query_ball_point(position[c], rayon))
        v = v[(surface.normale[v] @ surface.normale[c] > 0.5) & np.isin(zone[v], (dessous, dessus))]
        haut = zone[v] == dessus
        if min(haut.sum(), (~haut).sum()) < 25:
            continue
        normale = surface.normale[v].mean(0)
        normale = normale / np.linalg.norm(normale)
        d = position[v] - position[c]
        sens = d[haut].mean(0) - d[~haut].mean(0)
        sens -= (sens @ normale) * normale
        sens /= np.linalg.norm(sens) + 1e-9
        x, y, h = d @ sens, d @ np.cross(normale, sens), d @ normale
        loin = np.abs(x) > 1.3 * surface.taille  # la limite elle-même est arrondie par la découpe en cellules
        if loin.sum() < 40:
            continue
        base = np.column_stack([np.ones(len(x)), x, y, x**2, x * y, y**2, haut])[loin]
        marches.append(np.linalg.lstsq(base, h[loin], rcond=None)[0][-1])
    if len(marches) < 20:
        return None
    return float(np.median(marches)), float(np.mean(np.array(marches) > 0))
