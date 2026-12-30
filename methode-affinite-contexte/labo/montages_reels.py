"""Des montages en vraies photos sous plusieurs lampes, avec des paires sûres « même matière » et « autre matière ».

    python -m labo.montages_reels telecharger <dossier> [--jeux openillum,martine] [--objets a,b] [--vues 15] [--lampes 14] [--fils 8]
        Un `<jeu>/<objet>__<vue>.npz` par vue : photos divisées par l'éclairement de leur lampe, base sans reflet, zone sûre. Reprenable, les photos d'origine sont effacées après lecture.
    python -m labo.montages_reels monter <dossier> <sortie> [--n 1600] [--poses 2] [--lampes 6] [--fils 8]
        Des montages au format de `labo.lampes.simulee` dans `<sortie>/lampes/`, puis `<sortie>/recettes.jsonl` et `<sortie>/liste.json`.
    python -m labo.montages_reels planche <sortie> <planche.jpg> [--n 6]

Pourquoi : nos têtes apprennent les lampes sur des scènes simulées et sur des tissus plats. Ici la lumière, le relief, les ombres et les reflets sont ceux de vrais objets.
Une étiquette par point n'existe pas, mais deux faits sont sûrs : un objet fait d'une seule matière, et deux objets de matières clairement différentes. On découpe donc des morceaux d'objets pris
sous la même caméra et les mêmes lampes, et on les pose côte à côte sans les tourner : la lumière reste juste. Deux jeux, jamais mêlés dans un montage :
- OpenIllumination (CC BY 4.0) : caméras et lampes fixes, les mêmes pour tous les objets. Lecture et calibration de `labo.reel.openillum`.
- MARTINE (CC BY 4.0) : le dôme suit la caméra, donc toute pose de tout objet a la même lumière. Seules des fenêtres des archives sont lues, une pose tient dans 60 Mo.

Ce qui trahirait la réponse est retiré : les morceaux viennent de cellules à bord ondulé, deux morceaux voisins sont souvent du même objet, la couleur est redonnée morceau par morceau,
et le bruit est égalisé (un objet sombre éclairci serait plus bruité que les autres). Un reflet garde sa force et son blanc, comme dans `labo.tete_fine.poser_decor`.
"""

import argparse
import functools
import io
import json
import math
import multiprocessing
import shutil
import tempfile
from collections import namedtuple
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from labo.lampes import choisir, lister
from labo.reel import openillum as oi
from labo.robocloth import GRIS, LINEAIRE, bruit_lisse, couleurs, flou, forme_piece, octets, recolorer, silhouette, unite
from labo.visuel import COS_BIEN

# ------------------------------------------------------------------------------------------------ les objets

# `sature` : saturation minimale de l'albédo, `clair` : clarté minimale rapportée à celle de l'objet, `sauf` : teintes retirées, un intervalle de log(bleu / rouge), `tige` : cylindre vertical retiré (bas, haut, rayon, en mm depuis le centre)
Objet = namedtuple("Objet", "jeu matiere raison sature clair tige sauf", defaults=(0.0, 0.0, None, None))
OBJETS = {
    "obj_01_egg": Objet("openillum", "cordelette", "oeuf enroulé d'une même cordelette teinte. Les bandes blanches à fil brillant sont retirées par leur couleur", sauf=(-0.36, 0.2)),
    "obj_02_sculpture": Objet("openillum", "resine bronze", "statuette moulée, une seule patine sombre"),
    "obj_03_pumpkin": Objet("openillum", "citrouille peinte", "courge moulée et peinte. La queue grise est retirée", sature=0.3, tige=(15, 90, 20)),
    "obj_06_chicken": Objet("openillum", "plastique moule", "figurine en plastique, jaune et orange. Les yeux, blancs et noirs, sont retirés par leur couleur", sature=0.45, clair=0.3),
    "obj_07_pumpkin2": Objet("openillum", "feuilles tressees", "feuilles sèches tressées et enroulées. La queue en bois est retirée", tige=(20, 100, 20)),
    "obj_09_ball": Objet("openillum", "jute", "pelote de corde de jute"),
    "obj_10_pumpkin3": Objet("openillum", "toile", "courge cousue dans une toile à rayures tissées. La queue sombre est retirée", clair=0.35, tige=(15, 90, 25)),
    "obj_14_basketball": Objet("openillum", "caoutchouc", "ballon en caoutchouc grainé. Les joints et les marques noirs sont retirés", sature=0.5, clair=0.4),
    "obj_15_pumpkin4": Objet("openillum", "resine mate", "trois courges moulées et peintes en trois couleurs mates : même matière, autre couleur. La queue est retirée", clair=0.2, tige=(55, 120, 22)),
    "obj_19_cylinder": Objet("openillum", "papier", "cylindre couvert d'un papier vert uni. La tranche blanche est retirée par sa couleur", sature=0.3),
    "obj_20_greenhead": Objet("openillum", "tete peinte", "tête peinte en vert mat, points de repère dessinés dessus"),
    "vase": Objet("martine", "terre cuite", "coupe en terre cuite nue"),
    "candle": Objet("martine", "cire", "bougie. La mèche, sombre, est retirée", clair=0.4),
    "pillow": Objet("martine", "tissu imprime", "coussin d'un seul tissu à motif imprimé"),
    "petanque_ball": Objet("martine", "acier", "boule de pétanque en acier"),
    "colander": Objet("martine", "plastique gris", "passoire d'un seul plastique"),
    "wood": Objet("martine", "ecorce", "morceau d'écorce"),
    "spikes_ball": Objet("martine", "plastique souple", "balle à picots moulée d'une pièce"),
    "warrior_head": Objet("martine", "plastique imprime", "tête imprimée en 3D d'une pièce"),
    "bowl": Objet("martine", "inox", "saladier en inox"),
}
METAUX = {"acier", "inox"}  # la couleur du reflet fait partie de la matière : jamais recoloriés

# Vus sur les photos ou les vignettes publiques, et laissés de côté
ECARTES = {
    "obj_08_sculpture2": "nain verni de plusieurs matières ou finitions", "obj_11_pine": "gland : coque lisse et cupule bronzée, une ou deux matières",
    "obj_12_pine2": "pomme de pin : 2 à 10 niveaux sur 255, surtout du bruit et des creux noirs", "obj_17_pumpkin5": "émail moucheté et filets blancs, matière des filets inconnue",
    "rock": "objet de test déjà annoté", "lego": "objet de test déjà annoté, et briques transparentes", "glass": "transparent", "jam_pot": "transparent", "paw_pad": "translucide",
    "hammer_head": "bronze couvert de plaques de corrosion", "can": "fer nu, couvercle verni, reste de colle", "coin": "autre focale, échelle approchée", "knife": "trois matières",
    "surgery_saw": "métal et plastique", "surgery_scissors": "trop mince pour y découper un morceau", "whisk": "fils trop minces", "grid": "grille trop mince et cadre", "plant": "plante, terre et pot",
    "spine": "impression 3D voisine de warrior_head, pièces minces",
}
# Futurs juges, preuves et objets annotés : jamais téléchargés, jamais ouverts
INTERDITS = {"straw_hat", "obj_16_friends_cup", "obj_18_fabric_hat", "moka_pot", "sneakers", "plate", "minotaur", "buddha", "Shoe", "Moulage", "obj_13_mushroom", "obj_05_hedgehog", "obj_04_dolphin"}

# Dans une même famille, personne ne peut dire si deux objets font une ou deux matières : ils ne vont jamais dans le même montage
FAMILLES = [
    {"resine bronze", "citrouille peinte", "plastique moule", "resine mate", "tete peinte"},
    {"papier", "tete peinte", "resine mate", "citrouille peinte"},
    {"cordelette", "feuilles tressees", "jute"},
    {"plastique gris", "plastique souple", "plastique imprime"},
    {"acier", "inox"},
]


def douteux(a, b):
    """Deux objets qui ne forment pas une paire « autre matière » sûre. Deux jeux n'ont ni la même caméra ni les mêmes lampes."""
    A, B = OBJETS[a], OBJETS[b]
    return A.jeu != B.jeu or A.matiere == B.matiere or any(A.matiere in f and B.matiere in f for f in FAMILLES)


def permis(noms):
    for n in noms:
        if n in INTERDITS or n not in OBJETS:
            raise ValueError(f"{n} : objet interdit ou écarté ({ECARTES.get(n, 'réservé aux juges')})")
    return list(noms)


# ------------------------------------------------------------------------------------------------ d'une vue à son fichier


def lire_jpeg(code):
    return cv2.cvtColor(cv2.imdecode(np.asarray(code), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def ecrire_jpeg(x):
    t = io.BytesIO()
    Image.fromarray(x).save(t, "JPEG", quality=95, subsampling=0)
    return np.frombuffer(t.getvalue(), np.uint8)


QUANTILE = 0.25  # plus bas que dans `labo.visuel` (0,4) : sept à dix lampes utiles par point au lieu de vingt, un reflet y entrait
UTILES = 5


def base_sans_reflet(r, L):
    """(base, normales, lampes utiles) : la règle de `labo.lampes.images` (quantile bas de la couleur sous les lampes bien orientées), avec des normales tirées des photos au lieu du maillage. `r` [K, P, 3] photos divisées par l'éclairement, `L` [K, P, 3] vers la lampe.

    Une lampe sous 15 % du neuvième décile du pixel est dans l'ombre."""
    N, _ = oi.stereophotometrie(r, L)
    lum, cos = r.mean(-1), np.einsum("kpi,pi->kp", L, N)
    clair = (lum > np.maximum(0.15 * np.quantile(lum, 0.9, axis=0), 0.004)) & (cos > 0.02)
    ok = clair & (cos >= COS_BIEN)
    ok = np.where(ok.sum(0) >= 3, ok, clair)
    v = np.sort(np.where(ok[..., None], r / np.maximum(cos, 0.02)[..., None], np.inf), 0)
    rang = np.round(QUANTILE * np.maximum(ok.sum(0) - 1, 0)).astype(int)
    b = np.take_along_axis(v, rang[None, :, None], 0)[0]
    return np.where(np.isfinite(b), b, 0).astype(np.float32), N, clair


def zone_sure(objet, base, nz, utiles, interieur):
    """Les pixels [H, W] où l'on prendra des morceaux : loin du contour, de face, assez éclairés, et de la bonne matière (règles de `OBJETS`)."""
    o = OBJETS[objet]
    b = cv2.medianBlur(np.clip(base, 0, 4).astype(np.float32), 5)
    lisse = cv2.blur(b, (9, 9))  # la saturation se lit sur 2 mm : un fil sombre ou un brillant ne la change pas
    haut, bas = lisse.max(-1), lisse.min(-1)
    z = interieur & (nz > 0.35) & (utiles >= UTILES)
    if not z.any():
        return z
    if o.sauf:
        t = np.log((lisse[..., 2] + 1e-3) / (lisse[..., 0] + 1e-3))
        z &= (t < o.sauf[0]) | (t > o.sauf[1])
    if o.sature:
        z &= (haut - bas) / np.maximum(haut, 1e-4) > o.sature
    if o.clair:
        z &= b.max(-1) > o.clair * np.quantile(haut[z], 0.75) if z.any() else z
    z = cv2.morphologyEx(z.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))  # un pixel de trame ou de creux n'est pas un trou
    z = cv2.morphologyEx(z, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    n, e, s, _ = cv2.connectedComponentsWithStats(1 - z, connectivity=4)
    z[(s[:, 4] < 1000)[e] & interieur] = 1  # un trou de moins de 40 mm2 est un creux mal mesuré. Un oeil, une queue ou une lettre sont plus grands
    return cv2.erode(z, np.ones((5, 5), np.uint8)) > 0


def ecrire_vue(chemin, objet, r, L, numeros, mm, masque, retire=None):
    """`r` [K, H, W, 3] : photos divisées par l'éclairement, 1 pour un blanc parfait de face. `L` [K, H, W, 3] : vers la lampe, repère (droite, haut, observateur)."""
    k, h, w = r.shape[:3]
    bord = 2 * round(3 / mm) + 1  # 3 mm : le contour de l'objet, flou et rasant, ne doit pas entrer dans un morceau
    interieur = cv2.erode(np.pad(masque, 1).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (bord, bord)))[1:-1, 1:-1] > 0
    base, nz, utiles = np.zeros((h, w, 3), np.float32), np.zeros((h, w), np.float32), np.zeros((h, w), np.int32)
    y, x = np.nonzero(interieur)
    for a in range(0, len(y), 60_000):
        s = y[a:a + 60_000], x[a:a + 60_000]
        base[s], N, u = base_sans_reflet(r[:, s[0], s[1]], L[:, s[0], s[1]])
        nz[s], utiles[s] = N[:, 2], u.sum(0)
    zone = zone_sure(objet, base, nz, utiles, interieur if retire is None else interieur & ~retire)
    if zone.mean() < 0.02:
        return 0.0
    expo = 1 / max(float(np.quantile(r[:, zone], 0.9998)), float(np.quantile(base[zone], 0.99)), 0.05)
    ys, xs = np.nonzero(zone)
    s = slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1)
    paquet = {"base": ecrire_jpeg(octets(base[s] * expo)), **{f"i{j}": ecrire_jpeg(octets(r[j][s] * expo)) for j in range(k)}}
    paquet |= {"numeros": np.array(numeros), "lampes": unite(L[:, zone].mean(1)).astype(np.float32), "expo": np.float32(expo), "mm": np.float32(mm),
               "zone": np.packbits(zone[s]), "forme": np.array(zone[s].shape), "objet": np.array(objet)}
    provisoire = chemin.with_suffix(".tmp.npz")
    np.savez(provisoire, **paquet)
    provisoire.replace(chemin)
    return float(zone.sum()) * mm**2


# ------------------------------------------------------------------------------------------------ OpenIllumination

# Les deux premières lampes d'une prise n'ont pas une force fixe (la lampe 0 est déjà écartée par `labo.reel.openillum.lampes_libres`). Rapportée aux treize autres, la lampe 0 vaut 0,2 sur la figurine et 1,8 sur le cylindre dans la même vue, la lampe 1 vaut 0,65 sur le cylindre :
# elles diraient quel objet on regarde, et feraient briller un papier mat. Les autres tiennent à 10 ou 20 % près, pareil pour tous les objets
INSTABLES = (0, 1)
ELEVATION_MIN = -10  # degrés. Plus bas, on voit le support et le dessous de l'objet


def verticale(cams):
    """La verticale du banc : la direction à laquelle l'axe horizontal de toutes les caméras est perpendiculaire."""
    up = np.linalg.svd(np.array([R[:, 0] for _, R, _ in cams.values()]))[2][-1]
    return up * np.sign(up @ np.mean([-R[:, 1] for _, R, _ in cams.values()], 0))


def vues_oi(cams, n):
    up = verticale(cams)
    return [v for v in oi.VUES if v in cams and -cams[v][1][:, 2] @ up > math.sin(math.radians(ELEVATION_MIN))][:n]


def lampes_oi(positions, R, k):
    """`k` lampes de la caméra, les mêmes pour tous les objets : du bon côté (à moins de 75 degrés de l'axe de visée) et loin les unes des autres."""
    d = unite(oi.lampes_monde(positions))
    face = d @ -R[:, 2]
    face[list(INSTABLES)] = -1
    return sorted(choisir(d, (face > 0.26).astype(float), k, None))


def tige(objet, cam, centre, up, boite, q):
    """Le cylindre vertical qui porte la queue d'une courge, projeté dans la photo réduite."""
    y0, y1, x0, x1 = boite
    m = np.zeros(((y1 - y0) // q, (x1 - x0) // q), np.uint8)
    if OBJETS[objet].tige is None:
        return m > 0
    (K, R, C), (bas, haut, rayon) = cam, OBJETS[objet].tige
    P = (centre + np.outer(np.linspace(bas, haut, 12), up) - C) @ R @ oi.reduire_K(K, x0, y0, q).T
    p = np.round(P[:, :2] / P[:, 2:]).astype(np.int32)
    cv2.polylines(m, [p], False, 1, max(1, round(2 * rayon * K[0, 0] / q / float(P[:, 2].mean()))))
    return m > 0


def preparer_oi(tache):
    """Une vue d'un objet : télécharge, lit, écrit, efface les photos."""
    objet, vue, choix, dossier, centre, q = tache
    sortie = dossier / "openillum" / f"{objet}__{vue}.npz"
    if sortie.exists():
        with np.load(sortie) as z:
            if list(z["numeros"]) == list(choix):
                return f"{sortie.stem} déjà là"
    cv2.setNumThreads(1)
    d, url = dossier / "brut" / objet, f"{oi.BASE}OLAT/{objet}/Lights/"
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: oi._prendre(f"{url}{j:03d}/raw_undistorted/{vue}.jpg", d / vue / f"{j:03d}.jpg"), choix))
    cams = oi.cameras(d)
    K, R, C = cams[vue]
    masque = oi.lire_masque(d, vue)
    boite = y0, y1, x0, x1 = oi.cadre(masque, 8, q)
    r = oi.lire_vue(d, vue, choix, boite, q)
    y, x = np.mgrid[: r.shape[1], : r.shape[2]]
    rayons = np.stack([x, y, np.ones_like(x)], -1) @ np.linalg.inv(oi.reduire_K(K, x0, y0, q)).T  # repère caméra : droite, bas, avant
    c = R.T @ (centre - C)
    P = rayons * c[2]  # le plan de face qui passe par le centre de l'objet, comme dans `calibrer_gains`
    L = np.empty((len(choix), *P.shape), np.float32)
    for i, s in enumerate((oi.lampes_monde(np.load(d.parent / "light_pos.npy"))[choix] - C) @ R):
        l = s - P
        dist = np.linalg.norm(l, axis=-1, keepdims=True)
        r[i] *= (dist / oi.MM) ** 2
        L[i] = l / dist * [1, -1, -1]
    m = oi.reduire(masque[y0:y1, x0:x1].astype(np.float32), q) > 0.99
    aire = ecrire_vue(sortie, objet, r, L, choix, q * c[2] / K[0, 0], m, tige(objet, cams[vue], centre, verticale(cams), boite, q))
    shutil.rmtree(d / vue)
    return f"{sortie.stem} {aire / 100:.0f} cm2 sûrs"


def telecharger_oi(dossier, objets, n_vues, n_lampes, fils, gains, q=2):
    brut = dossier / "brut"
    (dossier / "openillum").mkdir(parents=True, exist_ok=True)
    oi._prendre(oi.BASE + "light_pos.npy", brut / "light_pos.npy")
    if not (brut / "gains.npy").exists():
        shutil.copy(gains or oi.racine() / "openillum" / "brut" / "gains.npy", brut / "gains.npy")
    taches = []
    for o in objets:
        d = brut / o
        petits = [(f"output/transforms_{s}.json", d / f"transforms_{s}.json") for s in ("train", "test")] + [(f"output/obj_masks/{v}.png", d / "masques" / f"{v}.png") for v in oi.VUES]
        with ThreadPoolExecutor(8) as ex:
            list(ex.map(lambda t: oi._prendre(f"{oi.BASE}OLAT/{o}/{t[0]}", t[1]), petits))
        cams = oi.cameras(d)
        vues = vues_oi(cams, n_vues)
        centre, _ = oi.centre_objet(cams, {v: oi.lire_masque(d, v) for v in vues})
        taches += [(o, v, lampes_oi(np.load(brut / "light_pos.npy"), cams[v][1], n_lampes), dossier, centre, q) for v in vues]
    return taches


# ------------------------------------------------------------------------------------------------ MARTINE

D4_MM, D4_FOCALE, D4_TAILLE = 700.0, 2800.0, (1594, 2392)  # distance de l'objet, focale et taille des images d4 (`docs/martine.md`). La focale varie de 1 % d'un objet à l'autre
BLANC_MARTINE = np.array([5.5, 4.6, 3.2], np.float32)  # pi fois l'image sur l'éclairement, pour un blanc : lu sur la sphère mate de calibration, d'albédo supposé 0,8
MARGE_D4 = 37  # le fond est noirci au-delà de 37 pixels du masque : le support connu, rogné d'autant, redonne le masque
FENETRE = 120_000_000


def membres(bloc, debut=0):
    """{nom: octets} des fichiers entiers d'un morceau de tar, pris n'importe où : les en-têtes sont calés sur 512 octets et portent « ustar »."""
    o, sortie = -debut % 512, {}
    while o + 512 <= len(bloc):
        if bloc[o + 257:o + 262] != b"ustar":
            o += 512
            continue
        n = int(bloc[o + 124:o + 136].rstrip(b"\0 ") or b"0", 8)
        if bloc[o + 156:o + 157] in (b"0", b"\0") and o + 512 + n <= len(bloc):
            sortie[bloc[o:o + 100].rstrip(b"\0").decode()] = bloc[o + 512:o + 512 + n]
        o += 512 + (n + 511) // 512 * 512
    return sortie


def poses_du_bloc(noms, minimum):
    """{pose: {lampe: nom}} des poses qui ont assez de lampes. Les LED 24 et 25 n'éclairent pas les poses basses : jamais prises."""
    poses = {}
    for n in noms:
        p = n.split("/")
        if len(p) >= 2 and p[-2].startswith("pose_") and p[-1].startswith("lighting_"):
            j = int(p[-1][9:11])
            if j not in (24, 25):
                poses.setdefault(int(p[-2][5:]), {})[j] = n
    return {k: v for k, v in poses.items() if len(v) >= minimum}


def eclairement_dome(leds, boite):
    """Direction vers chaque LED [K, H, W, 3] (droite, bas, avant) et éclairement [K, H, W] sur le plan de face à `D4_MM`."""
    y0, y1, x0, x1 = boite
    y, x = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    P = np.stack([(x - D4_TAILLE[1] / 2) / D4_FOCALE, (y - D4_TAILLE[0] / 2) / D4_FOCALE, np.ones_like(x)], -1) * D4_MM
    l = leds["pos"][:, None, None] - P
    r = np.linalg.norm(l, axis=-1)
    l = l / r[..., None]
    return l.astype(np.float32), (leds["I0"][:, None, None] * np.clip(-np.einsum("khwi,ki->khw", l, leds["axe"]), 1e-3, None) ** leds["mu"][:, None, None] / r**2).astype(np.float32)


def lire_exr(octets_exr):
    import OpenEXR

    with tempfile.NamedTemporaryFile(suffix=".exr") as t:  # OpenEXR ne lit que des fichiers
        t.write(octets_exr)
        t.flush()
        return OpenEXR.File(t.name).channels()["RGB"].pixels.astype(np.float32)


def vue_martine(chemin, objet, photos, leds):
    """`photos` {lampe: image d4}. Le masque vient du fond noirci."""
    numeros = [j for j, im in sorted(photos.items()) if np.quantile(im.mean(-1), 0.995) > 0.002]  # certaines LED voisines du bas sont noires aussi
    pile = np.stack([photos[j] for j in numeros])
    support = cv2.erode((pile.max((0, 3)) > 0).astype(np.uint8), np.ones((2 * MARGE_D4 + 1,) * 2, np.uint8))
    n, e, s, _ = cv2.connectedComponentsWithStats(support)
    if n < 2:
        return 0.0
    m = e == 1 + s[1:, 4].argmax()
    boite = y0, y1, x0, x1 = oi.cadre(m, 4, 1)
    l, ecl = eclairement_dome({c: v[numeros] for c, v in leds.items()}, boite)
    r = math.pi * pile[:, y0:y1, x0:x1] / ecl[..., None] / BLANC_MARTINE
    return ecrire_vue(chemin, objet, r.astype(np.float32), l * np.float32([1, -1, -1]), numeros, D4_MM / D4_FOCALE, m[y0:y1, x0:x1])


def preparer_martine(tache):
    """Une fenêtre d'une archive de Dataverse : deux poses au plus, `n_lampes` lampes bien réparties."""
    objet, archive, part, n_lampes, dossier = tache
    from affinite_contexte.lecture import lire_leds
    from donnees import commun, martine

    fini = dossier / "martine" / f"{objet}__{archive['id']}_{round(100 * part)}.ok"
    if fini.exists():
        return f"{fini.stem} déjà là"
    cv2.setNumThreads(1)
    debut = max(0, min(int(part * archive["taille"]), archive["taille"] - FENETRE)) // 512 * 512
    with martine._ouvrir(f"{martine.SERVEUR}/api/access/datafile/{archive['id']}", {"Range": f"bytes={debut}-{debut + FENETRE - 1}"}) as rep:
        assert rep.status == 206 or archive["taille"] <= FENETRE, "le serveur ignore les plages"
        fichiers = membres(rep.read(FENETRE), debut)
    leds = lire_leds(commun.racine() / "martine/calibration/lights/anisotropic.json")
    aires = []
    for pose, noms in list(poses_du_bloc(fichiers, 20).items())[:2]:
        choix = [int(j) for j in np.array(sorted(noms))[choisir(-leds["pos"][sorted(noms)] + [0, 0, D4_MM], np.ones(len(noms)), n_lampes)]]
        aires.append(vue_martine(dossier / "martine" / f"{objet}__p{pose:02d}.npz", objet, {j: lire_exr(fichiers[noms[j]]) for j in choix}, leds))
    if aires:
        fini.touch()
    return f"{fini.stem} {len(aires)} poses, cm2 sûrs {[round(a / 100) for a in aires]}"


def telecharger_martine(dossier, objets, n_lampes, fenetres=3):
    from donnees import commun, martine

    (dossier / "martine").mkdir(parents=True, exist_ok=True)
    if not (commun.racine() / "martine/calibration/lights/anisotropic.json").exists():
        martine.assurer_element("calibration/lights")
    taches = []
    for o in objets:
        L = martine.archives(f"{o}/mvps/d4")
        for i in range(fenetres):  # étalées sur toutes les archives : des poses éloignées
            u = (i + 0.5) / fenetres * len(L)
            taches.append((o, L[int(u)], u % 1, n_lampes, dossier))
    return taches


def _tenter(tache):
    f, t = tache
    try:
        return f(t), None
    except Exception as e:  # une vue de moins ne bloque pas les autres, et la commande se relance
        return None, f"{t[0]} {t[1] if isinstance(t[1], str) else t[1].get('nom')} : {type(e).__name__} {str(e)[:200]}"


def telecharger(dossier, jeux=("openillum", "martine"), objets=None, vues=15, lampes=14, fils=8, gains=None):
    objets = permis(objets or OBJETS)
    rates = 0
    for jeu in jeux:
        siens = [o for o in objets if OBJETS[o].jeu == jeu]
        if not siens:
            continue
        try:
            taches = [(preparer_oi, t) for t in telecharger_oi(dossier, siens, vues, lampes, fils, gains)] if jeu == "openillum" else [(preparer_martine, t) for t in telecharger_martine(dossier, siens, lampes)]
        except OSError as e:  # Dataverse refuse certaines adresses : l'autre jeu suffit pour monter
            print(f"ECHEC {jeu} : {type(e).__name__} {str(e)[:200]}", flush=True)
            rates += 1
            continue
        with ProcessPoolExecutor(fils, mp_context=multiprocessing.get_context("spawn")) as ex:
            for i, (dit, erreur) in enumerate(ex.map(_tenter, taches), 1):
                rates += erreur is not None
                print(f"{jeu} {i} sur {len(taches)} :", erreur and "ECHEC " + erreur or dit, flush=True)
    print("échecs :", rates, flush=True)
    return rates


# ------------------------------------------------------------------------------------------------ les montages

# Variance de la clarté x d'un pixel enregistré, a + b x. OpenIllumination : ce qui change entre deux lampes voisines sur les surfaces lisses (cylindre, tête, courges, figurine), de 0,015 à 0,45 de clarté.
# Une première valeur, dix fois plus basse, laissait un objet sombre éclairci bien plus granuleux que les autres. MARTINE : ordre de grandeur, jamais vérifié
BRUIT = {"openillum": (1.2e-5, 2.7e-4), "martine": (2e-6, 3e-5)}
NUMERO = 70_000


class Vue:
    """Un fichier de `telecharger`, remis à la finesse d'un montage. Linéaire, 1 pour un blanc de face."""

    def __init__(self, chemin):
        with np.load(chemin) as z:
            self.z = {k: z[k] for k in z.files}
        self.objet, self.mm, self.expo = str(self.z["objet"]), float(self.z["mm"]), float(self.z["expo"])
        self.numeros, h, w = [int(n) for n in self.z["numeros"]], *self.z["forme"]
        self.zone = np.unpackbits(self.z["zone"], count=h * w).reshape(h, w)

    def a(self, x, pas, mode=cv2.INTER_AREA):
        f = self.mm / pas
        return cv2.resize(x, (max(1, round(x.shape[1] * f)), max(1, round(x.shape[0] * f))), interpolation=mode if f < 1 else cv2.INTER_LINEAR)

    def image(self, nom, pas):
        return self.a(cv2.LUT(lire_jpeg(self.z[nom]), LINEAIRE), pas) / self.expo

    def bon(self, pas):
        return self.a(self.zone.astype(np.float32), pas) > 0.99


@functools.lru_cache(4)
def ouvrir(chemin):
    return Vue(chemin)


def catalogue(dossier):
    """{jeu: {objet: {vue: fichier}}}"""
    L = {}
    for f in sorted(dossier.glob("*/*__*.npz")):
        objet, vue = f.stem.split("__")
        if not f.name.endswith(".tmp.npz") and objet in OBJETS and objet not in INTERDITS:
            L.setdefault(OBJETS[objet].jeu, {}).setdefault(objet, {})[vue] = str(f)
    return L


def choisir_objets(rng, noms, k):
    """`k` objets au plus, tirés au hasard, sans couple douteux."""
    pris = []
    for i in rng.permutation(len(noms)):
        if len(pris) < k and not any(douteux(noms[i], p) for p in pris):
            pris.append(noms[i])
    return pris


def cellules(rng, objet, pas):
    """Étiquettes [H, W] de 1 à n : l'objet coupé en cellules de 25 à 60 mm à bord ondulé, puis des bandes, taches et lacets posés dessus. Leurs contours ne doivent rien aux objets photographiés."""
    H, W = objet.shape
    n = int(np.clip(objet.sum() * pas**2 / rng.uniform(25, 60) ** 2, 3, 14))
    ys, xs = np.nonzero(objet)
    i = rng.choice(len(ys), n, replace=False)
    a = rng.uniform(0.01, 0.05) * W
    y, x = np.mgrid[:H, :W].astype(np.float32)
    x, y = x + a * bruit_lisse(rng, (H, W), max(8, W // 8)), y + a * bruit_lisse(rng, (H, W), max(8, W // 8))
    p = (np.stack([(x - xs[k]) ** 2 + (y - ys[k]) ** 2 for k in i]).argmin(0) + 1) * objet
    for k in range(int(rng.integers(0, 5))):
        f = forme_piece(rng, objet)
        if 300 < f.sum() < 0.2 * objet.sum():
            p[f] = n + k + 1
    return p


def placer(rng, piece, bon, loin=()):
    """Le décalage (dy, dx) qui pose le morceau [h, w] tout entier dans la zone sûre, tiré au hasard, de préférence loin des centres déjà pris. Rien si aucun ne va."""
    q = 4
    h, w = piece.shape
    petit = lambda m: cv2.resize(m.astype(np.float32), (math.ceil(m.shape[1] / q), math.ceil(m.shape[0] / q)), interpolation=cv2.INTER_AREA)
    t, z = petit(piece), petit(bon)
    if z.shape[0] < 3 or z.shape[1] < 3:
        return None
    by, bx = t.shape
    c = cv2.matchTemplate(np.pad(z, ((by, by), (bx, bx))), t, cv2.TM_CCORR)
    ys, xs = np.nonzero(c > 0.985 * t.sum())
    if not len(ys):
        return None
    i = rng.integers(len(ys), size=min(len(ys), 6))
    if loin and rng.random() < 0.7:
        ecart = [min(math.hypot(ys[j] - by + by / 2 - a / q, xs[j] - bx + bx / 2 - b / q) for a, b in loin) for j in i]
        i = i[[int(np.argmax(ecart))]]
    return int(ys[i[0]] - by) * q, int(xs[i[0]] - bx) * q


def prendre(x, dy, dx, h, w):
    """La fenêtre [dy, dy + h] x [dx, dx + w] de `x`, zéro dehors."""
    r = np.zeros((h, w, *x.shape[2:]), x.dtype)
    a, b, c, d = max(dy, 0), min(dy + h, x.shape[0]), max(dx, 0), min(dx + w, x.shape[1])
    if a < b and c < d:
        r[a - dy:b - dy, c - dx:d - dx] = x[a:b, c:d]
    return r


def bruit_ajoute(y, gain, finesse, pire, bruit):
    """L'écart type à ajouter à la clarté `y` d'un morceau déjà repeint. Un gain g porte la variance a + b x à g² a + g b y : on complète jusqu'à celle du morceau le plus bruité, dans l'ombre comme en pleine lumière.

    `finesse` : ce que la réduction de l'image laisse de la variance. `pire` : les plus grands g² et g du montage, finesse comprise."""
    a, b = bruit
    return np.sqrt(np.maximum((pire[0] - finesse * gain**2) * a + (pire[1] - finesse * gain) * b * np.maximum(y, 0), 0))


def repeindre(x, base, moyenne, couleur, bruit=(0.0, 0.0)):
    """La base prend la nouvelle couleur, l'ombrage de la photo la multiplie, et ce qui dépasse la base est un reflet : il s'ajoute, blanc, sans changer de force.

    L'ombrage est un seul nombre par pixel, lu surtout sur les canaux forts de l'objet. Canal par canal, l'ombre d'un objet vert virait au rouge et le reflet d'un ballon orange au rose :
    la teinte d'origine se lisait encore. Et sans mettre le reflet à part, un objet sombre éclairci aurait des reflets géants.
    Un écart de moins de trois écarts types du `bruit` n'est pas un reflet : laissé tel quel, le grain d'un objet clair repeint en sombre devenait un semis de points blancs."""
    w = moyenne / max(float(moyenne.sum()), 1e-6)
    clarte, mate = x @ w, np.maximum(base @ w, 1e-4)
    plafond = 1.03 * mate + 3 * np.sqrt(bruit[0] + bruit[1] * mate)
    ombre = np.clip(np.minimum(clarte, plafond) / mate, 0, None)
    return (recolorer(base, 1.0, moyenne, couleur) * ombre[:, None] + np.maximum(clarte - plafond, 0)[:, None]).astype(np.float32)


def montage(rng, vues, n_lampes, teinte):
    """Un montage sous une caméra, ou rien s'il est trop vide. `vues` : [(étiquette, fichier)], `teinte` : graine des couleurs, la même pour toutes les poses."""
    V = [ouvrir(f) for _, f in vues]
    pas = float(rng.uniform(max(0.2, max(v.mm for v in V)), 0.5))
    cote = int(np.clip(rng.uniform(110, 230) / pas, 380, 800))
    pieces = cellules(rng, silhouette(rng, cote), pas)
    bons, pris, poses = [v.bon(pas) for v in V], [[] for _ in V], []
    noms = [int(p) for p in rng.permutation(np.unique(pieces[pieces > 0]))]
    for rang, p in enumerate(noms):
        ys, xs = np.nonzero(pieces == p)
        if len(ys) < 200:
            continue
        y0, x0 = ys.min(), xs.min()
        m = pieces[y0:ys.max() + 1, x0:xs.max() + 1] == p
        ordre = [rang, *rng.permutation(len(V))] if rang < len(V) else rng.permutation(len(V))  # chaque objet paraît d'abord une fois
        for t in ordre:
            ou = placer(rng, m, bons[t], pris[t])
            if ou is not None:
                pris[t].append((ou[0] + m.shape[0] / 2, ou[1] + m.shape[1] / 2))
                ici = m & prendre(bons[t], *ou, *m.shape)
                poses.append((int(t), y0, x0, ou, ici))
                break
    if len({t for t, *_ in poses}) < len(V) or sum(i.sum() for *_, i in poses) < 0.5 * (pieces > 0).sum():
        return None
    ecartees = INSTABLES if OBJETS[V[0].objet].jeu == "openillum" else ()
    communes = [n for n in V[0].numeros if n not in ecartees and all(n in v.numeros for v in V)]
    # part de surface éclairée par chaque lampe, sur les morceaux posés
    brutes = {(t, n): V[t].image(f"i{V[t].numeros.index(n)}", pas) for t in range(len(V)) for n in communes}
    bases = [v.image("base", pas) for v in V]
    bout = lambda x, ou, ici: prendre(x, *ou, *ici.shape)[ici]
    vu = np.array([[(bout(brutes[t, n], ou, ici).mean(-1) > 0.2 * bout(bases[t], ou, ici).mean(-1)).sum() for t, _, _, ou, ici in poses] for n in communes])
    L = np.array([V[0].z["lampes"][V[0].numeros.index(n)] for n in communes])
    gardees = choisir(L, vu.sum(1) / sum(i.sum() for *_, i in poses), n_lampes, int(rng.integers(100)))
    im, carte = np.zeros((len(gardees) + 1, cote, cote, 3), np.float32), np.zeros((cote, cote), np.uint8)
    moyennes = np.array([bout(bases[t], ou, ici).mean(0) for t, _, _, ou, ici in poses])
    par_objet, g = teinte.random() < 0.4, teinte
    if par_objet:  # une couleur par objet, sinon une par morceau : deux morceaux d'une matière diffèrent alors autant que deux matières
        siennes, genre = couleurs(g, np.array([moyennes[[q[0] == t for q in poses]].mean(0) for t in range(len(V))]), 0.6, 0.12)
        cibles = siennes[[q[0] for q in poses]] if genre != "origine" else None
    else:
        cibles, genre = couleurs(g, moyennes, 0.6, 0.12)
        cibles = cibles if genre != "origine" else None
    commun = min(3.0, 0.8 / max(float(moyennes.mean(1).max()), 1e-3))
    bruit = BRUIT[OBJETS[V[0].objet].jeu]
    teintes = []
    for i, (t, *_) in enumerate(poses):
        metal = OBJETS[V[t].objet].matiere in METAUX
        c = np.clip(moyennes[i] * (min(commun, 1.0) if metal else commun), 0.015, 0.95) if cibles is None or metal else cibles[i]
        teintes.append(c)
    gains = [float(np.mean(c) / max(m @ m / max(m.sum(), 1e-6), 1e-3)) for c, m in zip(teintes, moyennes)]  # la clarté de `repeindre` pèse les canaux par leur force
    finesses = [min(1.0, V[t].mm / pas) ** 2 for t, *_ in poses]
    marge = float(rng.uniform(1.0, 1.7))
    pire = marge * max(f * g**2 for f, g in zip(finesses, gains)), marge * max(f * g for f, g in zip(finesses, gains))
    for i, (t, y0, x0, ou, ici) in enumerate(poses):
        s = (slice(y0, y0 + ici.shape[0]), slice(x0, x0 + ici.shape[1]))
        base = bout(bases[t], ou, ici)
        for j, x in enumerate([base, *(bout(brutes[t, communes[n]], ou, ici) for n in gardees)]):
            y = repeindre(x, base, moyennes[i], teintes[i], bruit)
            force = bruit_ajoute(y.mean(-1), gains[i], finesses[i], pire, bruit) * (0.35 if j == 0 else 1.0)  # la base réunit plusieurs photos : moins bruitée
            grain = (force * rng.standard_normal(len(y)))[:, None] * teintes[i] / max(float(np.mean(teintes[i])), 1e-3)  # commun aux trois canaux, comme le grain que `repeindre` garde de la photo
            im[j][s][ici] = np.clip(y + grain, 0, None)
        carte[s][ici] = vues[t][0]
    ys, xs = np.nonzero(carte)
    s = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
    f = float(rng.uniform(0.35, 0.8))  # un même flou léger pour tous : un bord collé au pixel près n'existe pas sur une photo
    poids = flou((carte > 0).astype(np.float32), f)[..., None]
    paquet = {"m": carte[s], "pas": np.float32(pas), "lampes": L[gardees].astype(np.float32), "objets": np.array([v.objet for v in V])}
    for j, x in enumerate(im):
        o = octets((flou(x, f) / np.maximum(poids, 1e-3))[s])
        o[carte[s] == 0] = GRIS
        paquet[f"i{j}"] = ecrire_jpeg(o)
    return paquet


def recette(rng, cat):
    """Les objets d'un montage : un jeu, puis 2 à 5 objets sans couple douteux. Une fois sur huit un seul, coupé en morceaux éloignés."""
    jeux = [j for j in cat if len(cat[j]) > 1]
    noms = sorted(cat[jeux[int(rng.integers(len(jeux)))]])
    return choisir_objets(rng, noms, 1 if rng.random() < 0.125 else int(rng.integers(2, 6)))


_CAT = None


def _preparer_lot(cat):
    global _CAT
    cv2.setNumThreads(1)
    _CAT = cat


def _un_montage(tache):
    """Toutes les poses d'un numéro. Rend sa recette, avec les métaux que `labo.lampes.lister` lit."""
    num, graine, poses, n_lampes, sortie = tache
    rng = np.random.default_rng((graine, num))
    for _ in range(20):
        objets = recette(rng, _CAT)
        fichiers = _CAT[OBJETS[objets[0]].jeu]
        jeu = OBJETS[objets[0]].jeu
        if jeu == "openillum":  # une même caméra pour tous
            communes = sorted(set.intersection(*(set(fichiers[o]) for o in objets)))
            tirees = [[v] * len(objets) for v in rng.permutation(communes)]
        else:  # le dôme suit la caméra : chacun sa pose
            tirees = [[v[int(rng.integers(len(v)))] for v in (sorted(fichiers[o]) for o in objets)] for _ in range(3 * poses)]
        graine_teinte, faits = int(rng.integers(2**31)), []
        for vues in tirees:
            if len(faits) == poses:
                break
            p = montage(rng, [(i + 1, fichiers[o][v]) for i, (o, v) in enumerate(zip(objets, vues))], n_lampes, np.random.default_rng(graine_teinte))
            if p is not None:
                faits.append(p | {"vues": np.array(vues)})
            elif len(faits) == 0 and rng.random() < 0.3:
                break
        if faits:
            break
    else:
        return None
    for k, p in enumerate(faits):
        chemin = sortie / "lampes" / f"{num:05d}_{k}.npz"
        np.savez(chemin.with_suffix(".tmp.npz"), **p)
        chemin.with_suffix(".tmp.npz").replace(chemin)
    return {"n": num, "mats": [{"objet": o, "matiere": OBJETS[o].matiere, "sorte": "metal" if OBJETS[o].matiere in METAUX else "reel"} for o in objets]}


def monter(dossier, sortie, n=1600, poses=2, lampes=6, graine=1, fils=8):
    assert n <= 10_000, "numéros de 70000 à 79999"
    cat = catalogue(dossier)
    print({j: {o: len(v) for o, v in c.items()} for j, c in cat.items()}, flush=True)
    assert any(len(c) > 1 for c in cat.values()), f"pas assez d'objets dans {dossier}"
    (sortie / "lampes").mkdir(parents=True, exist_ok=True)
    carnet = sortie / "recettes.jsonl"
    deja = {json.loads(l)["n"] for l in carnet.read_text(encoding="utf-8").splitlines()} if carnet.exists() else set()
    taches = [(NUMERO + i, graine, poses, lampes, sortie) for i in range(n) if NUMERO + i not in deja]
    with ProcessPoolExecutor(fils, mp_context=multiprocessing.get_context("spawn"), initializer=_preparer_lot, initargs=(cat,)) as ex, carnet.open("a", encoding="utf-8") as f:
        for i, r in enumerate(ex.map(_un_montage, taches), 1):
            if r is not None:
                f.write(json.dumps(r) + "\n")
                f.flush()
            if i % 100 == 0 or i == len(taches):
                print(i, "sur", len(taches), flush=True)
    lister([sortie], sortie / "liste.json")


def planche(sortie, image, n=6, graine=0):
    """Une ligne par montage : la base, trois lampes, les étiquettes."""
    F = sorted(f for f in (sortie / "lampes").glob("*.npz") if not f.name.endswith(".tmp.npz"))
    F = [F[i] for i in sorted(np.random.default_rng(graine).choice(len(F), min(n, len(F)), replace=False))]
    palette, C = np.array([[128, 128, 128], [230, 80, 60], [70, 140, 230], [240, 200, 60], [90, 190, 110], [170, 100, 210]], np.uint8), 420
    toile = np.full((C * len(F), 5 * C, 3), 128, np.uint8)
    for i, f in enumerate(F):
        with np.load(f) as z:
            ims = [lire_jpeg(z[f"i{j}"]) for j in range(4)] + [palette[z["m"]]]
            dit = f"{f.stem} {', '.join(z['objets'])}"
        for j, x in enumerate(ims):
            s = C / max(x.shape[:2])
            x = cv2.resize(x, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if j < 4 else cv2.INTER_NEAREST)[:C, :C]
            toile[i * C:i * C + x.shape[0], j * C:j * C + x.shape[1]] = x
        cv2.putText(toile, dit, (6, i * C + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    Image.fromarray(toile).save(image, quality=92)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    liste = lambda t: [x for x in t.split(",") if x]
    t = s.add_parser("telecharger")
    t.add_argument("dossier", type=Path)
    t.add_argument("--jeux", type=liste, default=["openillum", "martine"])
    t.add_argument("--objets", type=liste)
    t.add_argument("--vues", type=int, default=15)
    t.add_argument("--lampes", type=int, default=14)
    t.add_argument("--fils", type=int, default=8)
    t.add_argument("--gains", type=Path, help="intensité de chaque lampe d'OpenIllumination (`labo.reel.openillum gains`). Par défaut celle de MATERIALS_SEG_DATA")
    t.set_defaults(faire=lambda a: telecharger(a.dossier, a.jeux, a.objets, a.vues, a.lampes, a.fils, a.gains))
    m = s.add_parser("monter")
    m.add_argument("dossier", type=Path)
    m.add_argument("sortie", type=Path)
    for nom, v in (("n", 1600), ("poses", 2), ("lampes", 6), ("graine", 1), ("fils", 8)):
        m.add_argument(f"--{nom}", type=int, default=v)
    m.set_defaults(faire=lambda a: monter(a.dossier, a.sortie, a.n, a.poses, a.lampes, a.graine, a.fils))
    q = s.add_parser("planche")
    q.add_argument("sortie", type=Path)
    q.add_argument("image", type=Path)
    q.add_argument("--n", type=int, default=6)
    q.add_argument("--graine", type=int, default=0)
    q.set_defaults(faire=lambda a: planche(a.sortie, a.image, a.n, a.graine))
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()
