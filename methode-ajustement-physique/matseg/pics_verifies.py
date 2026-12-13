"""E024. Vérification par point des profils locaux d'E023 pour des diélectriques opaques."""
import numpy as np
from scipy.spatial import cKDTree

from matseg.ajustement import couper, graphe_voisins
from matseg.pics_locaux import profils, voisinages, groupes

ALPHAS = np.geomspace(.0025, .95, 40)


def couts(d, alphas=ALPHAS):
    """Résidu du profil GGX, avec un terme diffus libre par point et pose, partagé entre LED.

    On travaille en réflectance apparente pi I / (E n.l). L'amplitude des reflets est
    supposée diélectrique (F0 de 4 %). Les incidences rasantes et les centres de pics
    sous-échantillonnés servent peu à estimer une largeur et sont exclus ici.
    """
    total = np.zeros((len(d["p"]), len(alphas)))
    occasions = np.zeros(len(total))
    for debut in range(0, len(d["point"]), 12000):
        s = slice(debut, debut + 12000)
        i = d["point"][s]
        n, v, l = d["n"][i], d["v"][s], d["l"][s]
        nl = np.einsum("njk,nk->nj", l, n)
        nv = (n*v).sum(1)[:, None]
        vh = np.sqrt((1 + d["lv"][s]) / 2)
        nh = ((nl + nv) / (2 * vh)).clip(-1, 1)
        bon = ((d["drapeaux"][s] == 0) & (nl > .35) & (nv > .35)
               & (nh < np.cos(np.radians(1.5))))
        bon &= bon.sum(1, keepdims=True) >= 5
        proche = bon & (nh > np.cos(np.radians(6)))
        np.add.at(occasions, i, proche.sum(1))
        q = np.pi * d["m"][s].mean(2) / np.maximum(nl, .01)
        # Échelle des excès, invariante à une constante diffuse ajoutée sur chaque pose.
        fond = (q * bon).sum(1, keepdims=True) / np.maximum(1, bon.sum(1, keepdims=True))
        w = bon / (1 + (np.maximum(q - fond, 0) / .20)**2)
        somme = np.maximum(w.sum(1, keepdims=True), 1e-12)
        fresnel = .04 + .96*(1-vh)**5
        nl = nl.clip(.35, 1)
        nv = nv.clip(.35, 1)
        for j, a in enumerate(alphas):
            a2 = a*a
            distribution = a2 / (1 - (1-a2)*nh**2)**2
            # Masquage de Smith GGX corrélé, divisé par 4 (n.l)(n.v).
            denom = 2*(nl*np.sqrt(a2 + (1-a2)*nv**2) + nv*np.sqrt(a2 + (1-a2)*nl**2))
            r = q - distribution * fresnel / denom
            r -= (w*r).sum(1, keepdims=True)/somme
            # Plancher de bruit constant pour ne pas amplifier les écarts numériques.
            cout = (w * (r*r + .005**2)).sum(1)
            np.add.at(total[:, j], i, cout)
    return total, occasions


def representants(cout, occasions, centres, classes):
    """Une largeur médiane sur les points centraux bien couverts de chaque proposition.

    Un voisinage de frontière peut mélanger deux profils. On refuse un nouveau groupe
    si ses points centraux redonnent un profil déjà représenté à un facteur 1,6 près.
    """
    candidats = []
    for g in sorted(classes, key=len, reverse=True):
        points = centres[g]
        fiables = points[occasions[points] >= 2]
        if len(fiables) < 6:
            continue
        j = int(np.rint(np.median(cout[fiables].argmin(1))))
        if all(abs(np.log(ALPHAS[j]/ALPHAS[k])) > np.log(1.6) for k in candidats):
            candidats.append(j)
    return candidats


def segmenter(d):
    p = d["p"]
    voisins = cKDTree(p).query(p, 64)[1]
    poses = np.random.default_rng(19).permutation(np.unique(d["pose"]))
    blocs = [profils(d, np.isin(d["pose"], lot)) for lot in np.array_split(poses, 2)]
    x, assez = voisinages(blocs, voisins)
    classes = groupes(x)
    resultat = {"supports": [len(g) for g in classes]}
    if len(classes) > 1:
        cout, occ = couts(d)
        gardes = representants(cout, occ, np.flatnonzero(assez), classes)
    else:
        gardes = []
    if len(gardes) <= 1:
        return dict(resultat, k=1, etiquettes=np.zeros(len(p), int))
    resultat["alpha"] = ALPHAS[gardes].tolist()
    log = np.log(np.maximum(cout[:, gardes], 1e-15))
    unaires = (log - log.min(1, keepdims=True)).clip(0, 4)
    graphe = graphe_voisins(p, 10, d["n"])
    labels = couper(unaires, graphe, .12)
    _, labels = np.unique(labels, return_inverse=True)
    return dict(resultat, k=int(labels.max()+1), etiquettes=labels)
