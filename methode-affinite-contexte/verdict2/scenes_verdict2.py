"""Les 8 scènes du second verdict gelé, w01 à w08 : objets assemblés, une seule bonne réponse par scène.

Le piège, la construction de l'objet et le nombre de matières sont écrits ici. Le reste (dimensions, rugosités,
couleurs, métaux, relief, orientation) est tiré de `GRAINE`, dans des plages écrites ici. Aucune valeur n'est retouchée
à la main après le tirage. La variable d'environnement `VERDICT2_ESSAI` remplace la graine pendant la mise au point.

Deux matières déclarées différentes sont séparables selon PROJET.md (« Ce qu'est un matériau ») :
- deux diélectriques lisses ont au moins `ECART_PROCHE` d'écart de rugosité Blender, et le plus souvent moins de 0,22
- un métal contre un diélectrique
- deux métaux, un gris et un coloré
- un relief en vrai déplacement, vu par l'image, contre une surface lisse
"""

import os

import numpy as np
import shapely
from shapely import affinity

import formes as fo
import objets as ob
import scenes_verdict as sv
from banc.commun import normer
from banc.modele import Materiau, Scene
from banc.scenes import bruit_3d

GRAINE = int(os.environ.get("VERDICT2_ESSAI", 20261225))
ECART_PROCHE = (0.12, 0.22)
PENTE_RELIEF = (0.28, 0.42)
PAS_RELIEF_MM = 0.34
BOMBE_RELIEF_MM = 0.3  # sans courbure, le calcul booléen simplifierait la grille fine qui porte le relief
PART_VISIBLE_MIN = 0.018
PART_DE_FACE_MIN = 0.003
# Une LED à la fois, avec un nombre d'échantillons par LED adapté à chaque pixel, comme les scènes réalistes du banc.
# Mesuré sur la pose 0 de la scène la plus bruitée : trois fois moins de bruit de rendu que les groupes de lumières à
# 4096 échantillons, en deux fois moins de temps. `flou_brillant` élargit un peu les reflets vus par rebond, jamais les
# reflets directs.
RENDU = {
    "par_led": True,
    "echantillons": 1024,
    "adaptatif_seuil": 0.004,
    "adaptatif_min": 64,
    "flou_brillant": 1.0,
}

# La recherche d'azimut du premier verdict est reprise telle quelle, avec les seuils de ce lot.
sv.PART_VISIBLE_MIN, sv.PART_DE_FACE_MIN = PART_VISIBLE_MIN, PART_DE_FACE_MIN


def hasard(numero):
    return np.random.default_rng([GRAINE, 2, numero])


def tirer_proches(h, n, bas):
    """n rugosités dans l'ordre croissant, chacune à ECART_PROCHE de la suivante. La plus basse est dans `bas`."""
    r = h.uniform(*bas) + np.r_[0, np.cumsum(h.uniform(*ECART_PROCHE, n - 1))]
    return [round(float(x), 3) for x in r]


def tirer_metal(h, noms):
    return str(h.choice(list(noms)))


def bande(centre, normale, demi):
    """Zone plate, d'épaisseur 2 `demi`, perpendiculaire à `normale`."""
    m = ob.Manifold.cube((900, 900, 2 * demi), True)
    return ob.placer(m, normale, origine=centre)


def scene(h, nom, piege, notes, s, materiaux, base, haut, exact=None, normales=None, rugosite_coin=None):
    """Pose l'objet sur le plateau à un azimut tiré au hasard, avec la règle de visibilité du premier verdict."""
    couleur = s.couleur.copy()
    for i, m in enumerate(materiaux):
        if m.metal:
            couleur[s.matiere == i] = m.couleur_metal
    v = s.v if exact is None else exact
    n = s.n if normales is None else normales
    angle, axes = sv.tirer_azimut(h, v, s.f, s.matiere, len(materiaux), base, haut)
    decalage = base - v[:, 2].min() * haut
    return Scene(
        nom=nom,
        piege=piege,
        sommets=v @ axes + decalage,
        faces=s.f,
        materiau_face=s.matiere,
        couleur_face=couleur,
        materiaux=materiaux,
        normales_sommets=n @ axes,
        notes=[*notes, f"graine {GRAINE}, azimut {np.degrees(angle):.1f} degrés"],
        maillage_donne=None if exact is None else (s.v @ axes + decalage, s.f),
        rugosite_coin=rugosite_coin,
        **RENDU,
    )


def rugosite_lisse(h, s, milieu, demi, longueurs):
    """Rugosité par coin de face, bruit lisse borné dans milieu ± demi, sans lien avec les pièces ni les couleurs."""
    champ = bruit_3d(s.v, int(h.integers(1, 10000)), longueurs=longueurs)
    return (milieu + demi * np.tanh(0.9 * champ))[s.f]


def w01(base, haut):
    """Réveil à cloches, penché vers l'arrière."""
    h = hasard(1)
    r_corps, prof = h.uniform(43, 47), h.uniform(32, 38)
    penche = np.radians(h.uniform(17, 23))
    r_cadran = r_corps - h.uniform(6.5, 8)
    r_tige = h.uniform(1.4, 1.8)
    boitier, chiffre, cadran, pied = tirer_proches(h, 4, (0.10, 0.18))
    gris, colore = tirer_metal(h, sv.METAUX_GRIS), tirer_metal(h, sv.METAUX_COLORES)
    r_gris, r_colore = (round(float(x), 3) for x in h.uniform(0.18, 0.34, 2))
    c_boitier, c_cadran, c_fort = sv.tirer_couleurs(h, 3)
    a = ob.Atelier()

    # Repère de l'horloge : z sort du cadran, y monte. Le tout est redressé à la fin par la matrice `axes`.
    ez = np.array([0, -np.cos(penche), np.sin(penche)])
    ey = np.array([0, np.sin(penche), np.cos(penche)])
    centre = np.array([0, 0, 0.0])

    def poser(m, x=0.0, y=0.0, z=0.0):
        return ob.placer(m, ez, [1, 0, 0], centre + np.array([x, 0, 0]) + y * ey + z * ez)

    corps = ob.moins(
        ob.galet(r_corps, prof, 9, 2.5, 200), ob.galet(r_cadran + 1.5, 20, 0, 0, 200).translate((0, 0, prof - 5))
    )
    a.ajouter(poser(corps), 0, c_boitier, "boitier")
    fond = ob.galet(r_cadran + 2, 3, 0, 0, 200).translate((0, 0, prof - 7.5))
    a.ajouter(poser(fond), 2, c_cadran, "cadran")
    t = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    r_lunette = r_cadran + 2.8
    lunette = ob.revolution(np.c_[r_lunette + 2.6 * np.cos(t), prof + 0.4 + 2.2 * np.sin(t)], 200)
    a.ajouter(poser(lunette), 3, [1, 1, 1], "lunette")

    # Chiffres, traits et aiguilles en relief sur le cadran.
    z0 = prof - 4.7
    for i in range(12):
        ang = np.pi / 2 - i * np.pi / 6
        if i % 3 == 0:
            p = affinity.translate(
                ob.texte(str(i or 12), h.uniform(9.5, 10.5)),
                0.70 * r_cadran * np.cos(ang),
                0.70 * r_cadran * np.sin(ang),
            )
        else:
            p = affinity.rotate(
                shapely.box(0.72 * r_cadran, -1.3, 0.92 * r_cadran, 1.3), np.degrees(ang), origin=(0, 0)
            )
        a.ajouter(poser(ob.plaque(p, 1.4, 0.4, 0.45), z=z0), 1, c_fort, "chiffres")
    for longueur, largeur, ang, z in ((0.50, 4.4, h.uniform(0, 360), 0.8), (0.74, 3.2, h.uniform(0, 360), 2.4)):
        aiguille = shapely.Polygon(
            [(-7, -largeur / 2), (-7, largeur / 2), (longueur * r_cadran, 0.9), (longueur * r_cadran, -0.9)]
        )
        a.ajouter(
            poser(ob.plaque(affinity.rotate(aiguille, ang, origin=(0, 0)), 1.5, 0.4, 0.45), z=z0 + z),
            1,
            c_fort,
            "aiguilles",
        )
    a.ajouter(poser(ob.galet(3.4, 7, 0, 1.2, 48), z=z0), 1, c_fort, "moyeu")

    # Cloches, marteau et poignée. Axe des cloches écarté de la verticale.
    r_cloche, ecart = h.uniform(18, 20), np.radians(h.uniform(33, 38))
    for cote in (-1, 1):
        axe = np.array([cote * np.sin(ecart), np.cos(ecart), 0])
        monde = axe[0] * np.array([1.0, 0, 0]) + axe[1] * ey
        milieu = 0.5 * prof * ez
        a.ajouter(ob.tige(milieu + (r_corps - 4) * monde, milieu + (r_corps + 12) * monde, 2.4), 3, [1, 1, 1], "tiges")
        u = np.linspace(0, np.pi / 2, 30)
        dehors = np.c_[r_cloche * np.cos(u), 0.80 * r_cloche * np.sin(u)]
        dedans = np.c_[(r_cloche - 1.8) * np.cos(u), 0.80 * r_cloche * np.sin(u) - 1.8][::-1]
        dedans = dedans[dedans[:, 1] > 0]
        cloche = ob.revolution(np.vstack([dehors, [[0, dedans[0, 1]]], dedans[1:], [[r_cloche - 1.8, 0]]]), 120)
        a.ajouter(ob.placer(cloche, monde, origine=milieu + (r_corps + 4.5) * monde), 4, [1, 1, 1], "cloches")
        a.ajouter(
            ob.placer(ob.galet(3.6, 4, 0, 1.4, 40), monde, origine=milieu + (r_corps + 3.8 + 0.8 * r_cloche) * monde),
            3,
            [1, 1, 1],
            "tiges",
        )
    haut_cloche = r_corps + 0.8 * r_cloche + 7
    u = np.linspace(0, np.pi, 40)
    largeur = np.sin(ecart) * (r_corps + 0.8 * r_cloche + 5)
    niveau = np.cos(ecart) * (r_corps + 0.8 * r_cloche + 5)
    arc = np.stack([largeur * np.cos(u), niveau + (haut_cloche - niveau + h.uniform(12, 18)) * np.sin(u)], 1)
    a.ajouter(ob.boudin(0.5 * prof * ez + arc[:, :1] * [1.0, 0, 0] + arc[:, 1:] * ey, r_tige), 3, [1, 1, 1], "poignee")
    p0, p1 = 0.5 * prof * ez + (r_corps - 3) * ey, 0.5 * prof * ez + (r_corps + 15) * ey
    a.ajouter(ob.tige(p0, p1, r_tige), 3, [1, 1, 1], "marteau")
    a.ajouter(
        ob.placer(ob.galet(4.2, 11, 1.2, 1.2, 48).translate((0, 0, -5.5)), [1, 0, 0], origine=p1),
        3,
        [1, 1, 1],
        "marteau",
    )

    # Pieds coniques, tournés vers le bas et vers l'avant.
    bas = -(r_corps + h.uniform(7, 10))
    for cote in (-1, 1):
        depart = 0.60 * prof * ez + cote * 0.52 * r_corps * np.array([1.0, 0, 0]) - 0.74 * r_corps * ey
        arrivee = np.array([cote * 0.74 * r_corps, depart[1] - 7, bas])
        a.ajouter(ob.boudin(np.linspace(depart, arrivee, 8), np.linspace(5.2, 7.6, 8), 40), 5, c_boitier, "pieds")
    depart = 0.12 * prof * ez - 0.70 * r_corps * ey
    a.ajouter(
        ob.boudin(np.linspace(depart, [0, depart[1] + 14, bas], 8), np.linspace(5.2, 7.6, 8), 40), 5, c_boitier, "pieds"
    )
    a.zone(
        poser(ob.galet(0.45 * r_cadran, 6, 0, 0).translate((0, 0, prof - 7.5))), couleur=c_boitier, pieces=("cadran",)
    )

    s = a.rendre()
    materiaux = [
        sv.dielectrique(boitier, "boitier"),
        sv.dielectrique(chiffre, "chiffres"),
        sv.dielectrique(cadran, "cadran"),
        sv.metal(gris, r_gris),
        sv.metal(colore, r_colore),
        sv.dielectrique(pied, "pieds"),
    ]
    return scene(
        h,
        "w01",
        "objet assemblé à six matières, pièces fines en relief, tiges et cloches",
        [
            f"boîtier de {2 * r_corps:.0f} mm, penché de {np.degrees(penche):.0f} degrés",
            "le disque central du cadran a la couleur du boîtier et la matière du cadran",
            "les pieds ont la couleur du boîtier",
        ],
        s,
        materiaux,
        base,
        haut,
    )


def w02(base, haut):
    """Coffret gainé d'une matière à relief, couvercle et sangles lisses."""
    h = hasard(2)
    lx, ly, haut_corps, haut_couvercle = h.uniform(112, 124), h.uniform(82, 92), h.uniform(40, 48), h.uniform(17, 21)
    exposant, evase = h.uniform(3.6, 5.0), h.uniform(0.05, 0.09)
    r = round(float(h.uniform(0.28, 0.55)), 3)
    c1, c2 = sv.tirer_couleurs(h, 2)
    a = ob.Atelier()
    contour = fo.superellipse(lx / 2, ly / 2, exposant, 360)
    fin = fo.superellipse(lx / 2, ly / 2, exposant, int(np.ceil(shapely.LinearRing(contour).length / PAS_RELIEF_MM)))

    def etage(z0, z1, e0, e1, arrondi, creux=0.0, elargi=0.0, porte_relief=False):
        """Tronc de section superelliptique, arête du haut arrondie."""
        c = (fin if porte_relief else contour) * (1 + elargi / (lx / 2))
        demi = lx / 2
        mur = fo.ligne([[e0, z0], [e1, z1 - arrondi]], PAS_RELIEF_MM if porte_relief else 1.5)
        if porte_relief:
            q = np.linspace(-1, 1, len(mur))
            mur[:, 0] += BOMBE_RELIEF_MM / demi * (1 - q**2)
        profil = np.vstack(
            [
                [[0.02, z0]],
                fo.ligne([[0.02, z0], [e0, z0]], 0.05)[1:],
                mur[1:],
                np.c_[
                    e1 - arrondi / demi * (1 - np.cos(np.radians(np.linspace(0, 90, 10)))),
                    z1 - arrondi + arrondi * np.sin(np.radians(np.linspace(0, 90, 10))),
                ][1:],
                fo.ligne([[e1 - arrondi / demi, z1], [0.02, z1 + creux]], 0.05)[1:],
            ]
        )
        return ob.tourne(profil[1:], c, z0, z1 + creux)

    a.ajouter(etage(0, haut_corps, 1.0, 1 - evase, 1.5, porte_relief=True), 1, c1, "corps")
    pied = etage(-4.5, 3.0, 1.0, 1.0, 1.5, elargi=1.6)
    a.ajouter(pied, 0, c1, "socle")
    e = 1 - evase
    couvercle = etage(haut_corps, haut_corps + haut_couvercle, e, e * 0.90, 6.0, creux=3.0, elargi=1.8)
    a.ajouter(couvercle, 0, c1, "couvercle")

    # Coussin à relief posé sur le couvercle, entre les sangles : même matière que la gaine du corps.
    coussin = ob.habiller(ob.nappe(lx, ly, haut_couvercle, 1.2, PAS_RELIEF_MM)) ^ ob.habiller(
        ob.prisme(affinity.scale(shapely.Polygon(contour), 0.39, 0.62), 60)
    )
    a.ajouter(ob.placer(coussin, origine=(0, 0, haut_corps + 3.6)), 1, c1, "coussin")

    # Deux sangles fines sur les parois et le couvercle, une boucle et un bouton, tous lisses.
    larg = h.uniform(4.6, 6.0)
    for x in h.uniform(0.24, 0.30) * lx * np.array([-1.0, 1.0]):
        coupe = ob.Manifold.cube((larg, 300, 300), True).translate((x, 0, 100))
        for z0, z1, e0, e1, arr, creux, el in (
            (0.5, haut_corps, 1.0, e, 1.5, 0.0, 1.0),
            (haut_corps, haut_corps + haut_couvercle + 1.0, e, e * 0.90, 6.0, 3.0, 2.9),
        ):
            a.ajouter(ob.habiller(etage(z0, z1, e0, e1, arr, creux, el)) ^ ob.habiller(coupe), 0, c1, "sangles")
        for cote in (-1, 1):
            y = cote * (ly / 2 * e + 2.0)
            boucle = ob.plaque(
                shapely.box(-larg / 2 - 2.6, -6, larg / 2 + 2.6, 6).difference(
                    shapely.box(-larg / 2 + 0.2, -3.2, larg / 2 - 0.2, 3.2)
                ),
                3.2,
                0.8,
                0.5,
            )
            a.ajouter(
                ob.placer(boucle, [0, cote, evase], [1, 0, 0], [x, y - cote * 0.6, 0.56 * haut_corps]), 0, c1, "boucles"
            )
    z = haut_corps + haut_couvercle
    a.ajouter(
        ob.placer(
            ob.reunir(ob.galet(4.2, 9, 0, 0.5, 64), ob.boule(8.0, 96).translate((0, 0, 14))), origine=(0, 0, z + 2.5)
        ),
        0,
        c1,
        "bouton",
    )

    # Motif de couleur imprimé, sans lien avec les matières.
    centres = np.c_[h.uniform(-0.42, 0.42, 5) * lx, h.uniform(-0.42, 0.42, 5) * ly]
    ronds = shapely.unary_union(
        [shapely.Point(p).buffer(x, quad_segs=24) for p, x in zip(centres, h.uniform(9, 17, 5))]
    )
    a.zone(ob.prisme(ronds, 200).translate((0, 0, -20)), couleur=c2)
    inclinee = normer(np.array([h.uniform(0.5, 1), h.uniform(-1, -0.5), h.uniform(0.5, 1.0)]))
    a.zone(bande([0, 0, 0.45 * haut_corps], inclinee, h.uniform(6, 9)), couleur=c2)

    s = a.rendre()
    famille = str(h.choice(fo.FAMILLES_RELIEF))
    periode, pente = h.uniform(*sv.PERIODE_RELIEF_MM), h.uniform(*PENTE_RELIEF)
    tour = shapely.LinearRing(contour).length
    angle_c = np.unwrap(np.arctan2(contour[:, 1] / ly, contour[:, 0] / lx))
    abscisse = np.r_[0, np.cumsum(np.linalg.norm(np.diff(contour, axis=0), axis=1))]

    def hauteur(p):
        t = np.mod(np.arctan2(p[:, 1] / ly, p[:, 0] / lx) - angle_c[0], 2 * np.pi)
        u = np.interp(t, np.r_[angle_c - angle_c[0], 2 * np.pi], np.r_[abscisse, tour])
        mur = fo.relief(famille, periode, pente, u, p[:, 2], tour)[0]
        dessus = fo.relief(famille, periode, pente, p[:, 0], p[:, 1], 1e4)[0]
        return np.where(p[:, 2] > haut_corps + 5, dessus, mur)

    exact, normales = ob.mettre_en_relief(s, 1, hauteur)
    creux = fo.relief(famille, periode, pente, np.zeros(1), np.zeros(1), tour)[1]
    return scene(
        h,
        "w02",
        "relief fin contre surface lisse, sangles fines, motif de couleur sans lien avec la matière",
        [
            f"relief « {famille} » en vrai déplacement, période {periode:.2f} mm, {creux:.2f} mm crête à creux",
            "même rugosité et mêmes deux couleurs pour les deux matières",
            "le maillage donné n'a pas le relief",
        ],
        s,
        [Materiau("lisse", rugosite=r), Materiau("relief", rugosite=r)],
        base,
        haut,
        exact,
        normales,
    )


def w03(base, haut):
    """Pupitre incliné : grille sur cavité, boutons cannelés, fenêtre imprimée, lettres et visserie."""
    h = hasard(3)
    larg, pente = h.uniform(126, 138), np.radians(h.uniform(48, 55))
    avant, longueur, dessus = h.uniform(13, 17), h.uniform(76, 84), h.uniform(20, 27)
    d, z = longueur * np.cos(pente), longueur * np.sin(pente)
    profil = [(0, 0), (d + dessus, 0), (d + dessus, avant + z), (d, avant + z), (0, avant)]
    r_boitier, r_bouton, r_fenetre = tirer_proches(h, 3, (0.12, 0.30))
    gris, colore = tirer_metal(h, sv.METAUX_GRIS), tirer_metal(h, sv.METAUX_COLORES)
    r_gris, r_colore = (round(float(x), 3) for x in h.uniform(0.18, 0.36, 2))
    c_boitier, c_fenetre, c_motif = sv.tirer_couleurs(h, 3)
    a = ob.Atelier()

    contour = shapely.Polygon(profil).buffer(-5).buffer(5, quad_segs=24)
    coque = ob.reunir(
        *(
            ob.placer(
                ob.plaque(affinity.scale(contour, x, 1, origin=(0, 0)), larg / 2, 2.6, 1.0, 8), [x, 0, 0], [0, x, 0]
            )
            for x in (1, -1)
        )
    )
    # Repère de la face inclinée : u le long de x, v vers le haut de la pente, n dehors.
    n, v = np.array([0, -np.sin(pente), np.cos(pente)]), np.array([0, np.cos(pente), np.sin(pente)])
    coin = np.array([0, 0, avant])

    def poser(m, u, w, e=0.0):
        return ob.placer(m, n, [1, 0, 0], coin + u * np.array([1.0, 0, 0]) + w * v + e * n)

    r_grille = h.uniform(23, 26)
    ug, wg = -larg / 2 + r_grille + 11, longueur * 0.52
    trou = ob.galet(r_grille - 2, 30, 0, 0, 160).translate((0, 0, -11))
    lf, hf = h.uniform(46, 52), h.uniform(19, 23)
    uf, wf = larg / 2 - lf / 2 - 10, longueur * 0.70
    creux = ob.prisme(shapely.box(-lf / 2, -hf / 2, lf / 2, hf / 2).buffer(-2).buffer(2), 20).translate((0, 0, -1.6))
    a.ajouter(ob.moins(coque, poser(trou, ug, wg), poser(creux, uf, wf)), 0, c_boitier, "boitier")
    fenetre = ob.prisme(shapely.box(-lf / 2 - 1, -hf / 2 - 1, lf / 2 + 1, hf / 2 + 1), 3).translate((0, 0, -4.4))
    a.ajouter(poser(fenetre, uf, wf), 2, c_fenetre, "fenetre")

    # Grille : anneau et barreaux fins au-dessus de la cavité.
    barre, vide = h.uniform(2.3, 3.0), h.uniform(2.6, 3.4)
    lames = [shapely.box(-40, y - barre / 2, 40, y + barre / 2) for y in np.arange(-6, 7) * (barre + vide)]
    disque = shapely.Point(0, 0).buffer(r_grille, quad_segs=48)
    plat = shapely.unary_union(
        [disque.difference(disque.buffer(-3.2)), *(x.intersection(disque.buffer(-1)) for x in lames)]
    )
    a.ajouter(poser(ob.plaque(plat, 3.0, 0.7, 0.6), ug, wg, -1.2), 3, [1, 1, 1], "grille")

    # Boutons cannelés, de la couleur du boîtier.
    r_b, h_b = h.uniform(9.5, 11), h.uniform(11, 14)
    t = np.linspace(0, 2 * np.pi, 360, endpoint=False)
    cannele = shapely.Polygon((r_b + 0.75 * np.cos(16 * t))[:, None] * np.c_[np.cos(t), np.sin(t)])
    for u in (uf - lf / 2 + r_b + 2, uf + lf / 2 - r_b - 2):
        bouton = ob.reunir(ob.galet(r_b + 2.4, 3.2, 0, 1.0, 96), ob.plaque(cannele, h_b, 1.6, 0.5, 7))
        a.ajouter(poser(bouton, u, longueur * 0.27, -0.6), 1, c_boitier, "boutons")
        index = ob.plaque(
            affinity.rotate(shapely.box(1.5, -1.2, r_b - 1.5, 1.2), h.uniform(0, 360), origin=(0, 0)), 1.6, 0.5, 0.5
        )
        a.ajouter(poser(index, u, longueur * 0.27, h_b - 1.4), 1, c_motif, "boutons")

    # Lettres en métal coloré sous la grille, vis aux coins.
    mot = ob.texte("".join(h.choice(list("ABEFHKLMNRTX"), 5)), h.uniform(11.0, 12.5))
    a.ajouter(poser(ob.plaque(mot, 2.6, 0.5, 0.35), ug + 3, 8.8, -0.6), 4, [1, 1, 1], "lettres")
    for u in (-larg / 2 + 7.5, larg / 2 - 7.5):
        x = h.uniform(0, np.pi)
        a.ajouter(
            poser(ob.placer(ob.vis(3.6, 2.0, 1.1), [0, 0, 1], [np.cos(x), np.sin(x), 0]), u, longueur - 7.5),
            3,
            [1, 1, 1],
            "vis",
        )

    # Poignée sur le dessus et antenne.
    z1, y1 = avant + z, d + dessus / 2
    s_ = np.linspace(0, np.pi, 40)
    arche = np.c_[
        0.33 * larg * np.sign(np.cos(s_)) * np.abs(np.cos(s_)) ** 0.5,
        np.full(40, y1),
        z1 - 2 + h.uniform(20, 25) * np.sin(s_) ** 0.5,
    ]
    a.ajouter(ob.boudin(fo.ligne(arche, 2.5), h.uniform(3.4, 4.2), 40), 1, c_boitier, "poignee")
    pied_antenne = np.array([larg / 2 - 9, y1, z1 - 2])
    bout = pied_antenne + np.array([h.uniform(8, 20), h.uniform(-4, 4), h.uniform(62, 74)])
    a.ajouter(
        ob.reunir(
            ob.placer(ob.galet(4.4, 8, 0, 1.2, 48), [0, 0, 1], origine=pied_antenne),
            ob.tige(pied_antenne, pied_antenne + 0.55 * (bout - pied_antenne), 2.1),
            ob.tige(pied_antenne, bout, 1.4),
            ob.placer(ob.boule(2.9, 48), origine=bout),
        ),
        3,
        [1, 1, 1],
        "antenne",
    )

    # Graduations imprimées dans la fenêtre et bande de couleur : de la couleur, pas de la matière.
    traits = [
        shapely.box(x - 0.7, -hf / 2 + 3, x + 0.7, -hf / 2 + (9 if i % 3 == 0 else 6.5))
        for i, x in enumerate(np.linspace(-lf / 2 + 5, lf / 2 - 5, 13))
    ]
    nombres = affinity.translate(ob.texte("88 96 104", 5.0), 0, hf / 2 - 6)
    a.zone(
        poser(ob.prisme(shapely.unary_union([*traits, nombres]), 5), uf, wf, -3), couleur=c_motif, pieces=("fenetre",)
    )
    a.zone(
        bande([0, 0, 0], normer(np.array([1.0, h.uniform(-0.5, 0.5), h.uniform(0.3, 0.8)])), h.uniform(7, 10)),
        couleur=c_motif,
        pieces=("boitier", "poignee"),
    )

    s = a.rendre()
    return scene(
        h,
        "w03",
        "cinq matières : grille fine sur cavité, boutons de la couleur du boîtier, lettres minoritaires",
        [
            f"pupitre de {larg:.0f} mm de large, face inclinée de {np.degrees(pente):.0f} degrés",
            "boutons et poignée d'une matière proche de celle du boîtier, à même couleur",
            "graduations de la fenêtre et bande du boîtier imprimées : elles ne comptent pas",
        ],
        s,
        [
            sv.dielectrique(r_boitier, "boitier"),
            sv.dielectrique(r_bouton, "boutons"),
            sv.dielectrique(r_fenetre, "fenetre"),
            sv.metal(gris, r_gris),
            sv.metal(colore, r_colore),
        ],
        base,
        haut,
    )


def w04(base, haut):
    """Lanterne ajourée d'une seule coulée de métal, à rugosité variable."""
    h = hasard(4)
    r_socle, h_socle, h_cage = h.uniform(42, 47), h.uniform(12, 15), h.uniform(50, 60)
    r_cage, n_col = r_socle - h.uniform(8, 10), int(h.integers(9, 13))
    nom = tirer_metal(h, [*sv.METAUX_GRIS, *sv.METAUX_COLORES])
    pieces = [ob.galet(r_socle, h_socle, 2, 3.5, 180), ob.galet(r_socle + 4, 4.5, 0, 2, 180)]
    phase = h.uniform(0, 2 * np.pi)
    for i in range(4):
        t = phase + i * np.pi / 2
        pieces.append(
            ob.boule(6.5, 64).translate((float((r_socle - 3) * np.cos(t)), float((r_socle - 3) * np.sin(t)), -2.0))
        )
    # Colonnes torsadées, fines, et anneaux de renfort.
    s = np.linspace(0, 1, 40)
    vrille = h.uniform(0.25, 0.5) * h.choice([-1, 1])
    for i in range(n_col):
        t = 2 * np.pi * i / n_col + vrille * s
        r = r_cage + 5.0 * np.sin(np.pi * s)
        pieces.append(
            ob.boudin(
                np.c_[r * np.cos(t), r * np.sin(t), h_socle - 2 + (h_cage + 4) * s],
                1.7 + 0.7 * np.abs(2 * s - 1) ** 3,
                24,
            )
        )
    milieu = h_socle + h_cage / 2
    pieces.append(ob.anneau(r_cage + 5.0, 1.8, 180).translate((0, 0, float(milieu))))
    # Godet creux au centre.
    r_g = h.uniform(14, 17)
    godet = ob.moins(ob.galet(r_g, 24, 0, 1.2, 120), ob.galet(r_g - 3, 30, 3, 0, 120).translate((0, 0, 5)))
    pieces.append(ob.placer(godet, origine=(0, 0, h_socle - 1)))
    # Toit conique percé, côtes rayonnantes, boule et anneau de suspension.
    z = h_socle + h_cage
    r_toit, h_toit = r_socle + 1, h.uniform(27, 33)
    p = [[0, z], [r_toit, z], [r_toit, z + 5], [r_toit - 4, z + 8], [11, z + h_toit], [0, z + h_toit]]
    interieur = [[0, z - 1], [r_toit - 6, z - 1], [r_toit - 6, z + 3], [9, z + h_toit - 5], [0, z + h_toit - 5]]
    toit = ob.moins(ob.revolution(fo.ligne([*p, p[0]], 3.0)[:-1], 180), ob.revolution(interieur, 180))
    trous = []
    incline = np.arctan2(h_toit - 8, r_toit - 15)
    for i in range(10):
        t = phase + 2 * np.pi * i / 10
        e = np.array([np.cos(t), np.sin(t), 0])
        n = np.sin(incline) * e + np.cos(incline) * np.array([0, 0, 1.0])
        c = 0.62 * r_toit * e + [0, 0, z + 8 + (r_toit - 4 - 0.62 * r_toit) * np.tan(incline)]
        trous.append(ob.placer(ob.galet(4.4, 16, 0, 0, 48).translate((0, 0, -8)), n, origine=c))
    pieces.append(ob.moins(toit, *trous))
    for i in range(10):
        t = phase + 2 * np.pi * (i + 0.5) / 10
        e = np.array([np.cos(t), np.sin(t), 0])
        pieces.append(ob.tige((r_toit - 3) * e + [0, 0, z + 7.4], 11 * e + [0, 0, z + h_toit], 1.5, 20))
    pieces.append(ob.galet(12, 7, 1.5, 2.5, 96).translate((0, 0, float(z + h_toit - 2))))
    r_anneau = h.uniform(11, 14)
    pieces.append(
        ob.placer(
            ob.anneau(r_anneau, 2.2), [np.cos(phase), np.sin(phase), 0], origine=[0, 0, z + h_toit + 3 + r_anneau]
        )
    )
    # Lettres en relief sur le socle, courbées par petits blocs.
    for i, lettre in enumerate(h.choice(list("ABEHKMNRSX"), 14)):
        t = 2 * np.pi * i / 14
        e = np.array([np.cos(t), np.sin(t), 0])
        pieces.append(
            ob.placer(
                ob.plaque(ob.texte(str(lettre), 6.0), 2.6, 0.4, 0.35),
                e,
                [-np.sin(t), np.cos(t), 0],
                (r_socle - 1.2) * e + [0, 0, 0.5 * h_socle + 1.4],
            )
        )
    a = ob.Atelier()
    a.ajouter(ob.reunir(*pieces), 0, [1, 1, 1], "coulee")
    s = a.rendre(2.2)
    milieu, demi = h.uniform(0.32, 0.42), h.uniform(0.06, 0.09)
    coins = rugosite_lisse(h, s, milieu, demi, (14.0, 30.0, 60.0))
    return scene(
        h,
        "w04",
        "une seule matière : beaucoup de détails, cavités, inter-réflexions, rugosité variable (Q15)",
        [
            f"lanterne à {n_col} colonnes, en {nom}",
            f"rugosité lisse entre {milieu - demi:.3f} et {milieu + demi:.3f}",
            "bonne réponse : une seule matière",
        ],
        s,
        [
            Materiau(
                nom,
                rugosite=round(float(milieu), 3),
                metal=1.0,
                rugosite_variable=True,
                couleur_metal={**sv.METAUX_GRIS, **sv.METAUX_COLORES}[nom],
            )
        ],
        base,
        haut,
        rugosite_coin=coins,
    )


def w05(base, haut):
    """Panier en fil métallique, plein de boules à bandes de couleur, poignées gainées."""
    h = hasard(5)
    r_bas, evase, hauteur = h.uniform(44, 48), h.uniform(1.24, 1.36), h.uniform(50, 60)
    fil, n_fils = h.uniform(1.15, 1.5), int(h.integers(17, 23))
    gris = tirer_metal(h, sv.METAUX_GRIS)
    r_gris = round(float(h.uniform(0.18, 0.34)), 3)
    ra, rb = h.permutation(tirer_proches(h, 2, (0.12, 0.34)))
    couleurs = sv.tirer_couleurs(h, 4)
    a = ob.Atelier()
    q = np.linspace(0, 1, 24)
    rayon = lambda x: r_bas * (1 + (evase - 1) * x**0.8)
    for i in range(n_fils):
        t = 2 * np.pi * i / n_fils
        a.ajouter(
            ob.boudin(np.c_[rayon(q) * np.cos(t), rayon(q) * np.sin(t), fil + (hauteur - fil) * q], fil, 20),
            2,
            [1, 1, 1],
            "fils",
        )
    for x in (0.0, 0.34, 0.68):
        a.ajouter(
            ob.anneau(rayon(x) + (fil if x else 0), 1.25 * fil, 200, 20).translate(
                (0, 0, float(fil + (hauteur - fil) * x))
            ),
            2,
            [1, 1, 1],
            "fils",
        )
    a.ajouter(ob.anneau(rayon(1.0), h.uniform(2.7, 3.2), 200).translate((0, 0, float(hauteur))), 2, [1, 1, 1], "bord")
    for x in np.linspace(-0.8, 0.8, 7) * r_bas:
        y = np.sqrt(r_bas**2 - x**2)
        a.ajouter(ob.tige([x, -y, fil], [x, y, fil], fil, 20), 2, [1, 1, 1], "fils")

    # Poignées : arceau en métal, gaine de la même matière qu'une partie des boules.
    r1 = rayon(1.0)
    demi, saillie, montee = h.uniform(21, 25), h.uniform(17, 21), h.uniform(5, 10)
    u = np.linspace(-1, 1, 60)
    for cote in (-1, 1):
        bosse = np.maximum(1 - np.abs(u) ** 3.2, 0) ** (1 / 2.2)
        y = demi * u
        arc = np.c_[cote * (np.sqrt(r1**2 - y**2) + saillie * bosse), y, hauteur + montee * bosse]
        a.ajouter(ob.boudin(arc, 1.9, 24), 2, [1, 1, 1], "arceaux")
        a.ajouter(ob.boudin(arc[np.abs(u) < 0.62], h.uniform(4.4, 5.2), 40), 0, couleurs[3], "gaines")

    # Quatre boules au fond et une au-dessus.
    x_r = 0.32
    r_boule = (rayon(x_r) - 2.0 * fil) / 2.46
    rho = r_boule * np.sqrt(2) * 1.015
    phase = h.uniform(0, np.pi / 2)
    centres = [
        [rho * np.cos(phase + i * np.pi / 2), rho * np.sin(phase + i * np.pi / 2), 2 * fil + r_boule - 0.4]
        for i in range(4)
    ]
    centres.append([0, 0, centres[0][2] + np.sqrt(4 * r_boule**2 - rho**2) - 0.2])
    matieres = [0, 1, 0, 1, int(h.integers(0, 2))]
    fonds = [couleurs[0], couleurs[0], couleurs[1], couleurs[2], couleurs[h.integers(0, 3)]]
    for i, (c, m, k) in enumerate(zip(centres, matieres, fonds)):
        a.ajouter(ob.placer(ob.boule(r_boule, 144), normer(h.normal(size=3)), origine=c), m, k, f"boule{i}")
        autre = couleurs[int(h.choice([j for j in range(3) if not np.allclose(couleurs[j], k)]))]
        axe = normer(h.normal(size=3))
        a.zone(
            bande(np.array(c) + h.uniform(-0.4, 0.4) * r_boule * axe, axe, h.uniform(0.16, 0.30) * r_boule),
            couleur=autre,
            pieces=(f"boule{i}",),
        )
    s = a.rendre()
    return scene(
        h,
        "w05",
        "grille fine devant des objets de deux matières proches, couleurs croisées",
        [
            f"panier de {2 * r1:.0f} mm, {n_fils} fils de {2 * fil:.1f} mm",
            "cinq boules à bandes, deux matières qui partagent leurs couleurs",
            "les gaines des poignées ont la matière de deux boules au moins, dans une autre couleur",
        ],
        s,
        [sv.dielectrique(float(ra), "boules_a"), sv.dielectrique(float(rb), "boules_b"), sv.metal(gris, r_gris)],
        base,
        haut,
    )


def w06(base, haut):
    """Lampe de poche couchée : prise moletée, ailettes, réflecteur creux, agrafe et bouton."""
    h = hasard(6)
    r_corps, long_corps = h.uniform(15.5, 17.5), h.uniform(92, 104)
    r_tete, long_tete = h.uniform(25, 28), h.uniform(46, 51)
    r_lisse, r_bouton = tirer_proches(h, 2, (0.14, 0.38))
    gris, colore = tirer_metal(h, sv.METAUX_GRIS), tirer_metal(h, sv.METAUX_COLORES)
    r_gris, r_colore = (round(float(x), 3) for x in h.uniform(0.16, 0.32, 2))
    c_corps, c_tete = sv.tirer_couleurs(h, 2)
    a = ob.Atelier()
    # Axe de la lampe selon z, tête en haut. Elle est couchée à la fin.
    col = long_corps + 14
    a.ajouter(ob.galet(r_corps + 1.6, 15, 3, 1.5, 180), 0, c_tete, "culot")
    a.ajouter(ob.galet(r_corps, long_corps + 4, 1, 1, 180), 0, c_corps, "corps")
    pas, rainure = h.uniform(5.0, 5.8), h.uniform(2.3, 2.8)
    dehors = [[0, long_corps], [r_corps + 1.2, long_corps], [r_tete, col]]
    for i in range(4):
        z = col + 3 + i * pas
        dehors += [[r_tete, z], [r_tete - 3.6, z], [r_tete - 3.6, z + rainure], [r_tete, z + rainure]]
    fin = col + long_tete - 14
    dehors += [[r_tete, fin], [0, fin]]
    creux_bas, r_creux = fin - 17, r_tete - 5.5
    s_ = np.linspace(0, 1, 26)
    parabole = np.c_[4 + (r_creux - 4) * s_**0.55, creux_bas + (fin + 8 - creux_bas) * s_]
    cuve = np.vstack([[[0, creux_bas]], parabole, [[0, fin + 8]]])
    a.ajouter(ob.moins(ob.revolution(dehors, 180), ob.revolution(cuve, 180)), 0, c_tete, "tete")
    a.ajouter(
        ob.moins(
            ob.galet(r_tete + 1.4, 8.0, 1.2, 2.0, 180).translate((0, 0, float(fin - 1))), ob.revolution(cuve, 180)
        ),
        4,
        [1, 1, 1],
        "bague",
    )
    # Le réflecteur couvre la cavité, sous la bague. Sa zone suit la cuve, à 0,8 mm dans l'épaisseur.
    bord = parabole[parabole[:, 1] < fin + 1.5] + [0.8, 0]
    reflecteur = ob.revolution(
        np.vstack(
            [
                [[0, creux_bas - 0.8]],
                [[bord[0, 0], creux_bas - 0.8]],
                bord,
                [[bord[-1, 0], fin + 1.5]],
                [[0, fin + 1.5]],
            ]
        ),
        180,
    )
    a.zone(reflecteur, matiere=3, pieces=("tete", "bague"))
    a.ajouter(
        ob.reunir(ob.galet(4.2, 9, 0, 0, 64), ob.boule(4.2, 64).translate((0, 0, 9))).translate(
            (0, 0, float(creux_bas - 1))
        ),
        0,
        c_corps,
        "ampoule",
    )

    # Prise en relief, entre le culot et le bouton.
    g0, g1 = 22.0, 22.0 + h.uniform(44, 50)
    q = np.linspace(-1, 1, int(np.ceil((g1 - g0) / PAS_RELIEF_MM)) + 1)
    r_prise = r_corps + 0.5
    manchon = fo.coque(
        fo.tourner(
            np.c_[r_prise + BOMBE_RELIEF_MM * (1 - q**2), (g0 + g1) / 2 + q * (g1 - g0) / 2],
            fo.cercle(int(np.ceil(2 * np.pi * r_prise / PAS_RELIEF_MM))),
        ),
        [0, 0, g0],
        [0, 0, g1],
    )
    a.ajouter(ob.solide(manchon.v, manchon.f), 1, c_corps, "prise")

    # Bouton long et agrafe, sur deux côtés de la lampe.
    angle_bouton, angle_agrafe = np.radians(h.uniform(40, 55)), np.radians(h.uniform(-60, -40))
    ex = lambda t: np.array([np.sin(t), np.cos(t), 0])
    long_b, larg_b = h.uniform(24, 28), h.uniform(12, 14)
    pilule = shapely.LineString([(-long_b / 2 + larg_b / 2, 0), (long_b / 2 - larg_b / 2, 0)]).buffer(
        larg_b / 2, quad_segs=24
    )
    a.ajouter(
        ob.placer(
            ob.plaque(pilule, 6.5, 2.2, 0.7, 8),
            ex(angle_bouton),
            [0, 0, 1],
            (r_corps - 3) * ex(angle_bouton) + [0, 0, (g1 + long_corps + 4) / 2 + 1],
        ),
        2,
        c_corps,
        "bouton",
    )
    e = ex(angle_agrafe)
    ligne = np.array(
        [[r_corps - 1, 12.0], [r_corps + 5, 14.0], [r_corps + 5, 30.0], [r_corps + 3.6, 58.0], [r_corps + 5.4, 66.0]]
    )
    lame = shapely.LineString(ligne).buffer(1.1, cap_style="flat", join_style="round")
    agrafe = ob.placer(ob.plaque(lame, 6.4, 0.5, 0.6), origine=(0, 0, -3.2))
    # Dans le plan de la lame, x est le rayon et y la hauteur le long de la lampe.
    a.ajouter(ob.placer(agrafe, np.cross(e, [0, 0, 1.0]), e), 3, [1, 1, 1], "agrafe")
    a.ajouter(ob.placer(ob.anneau(9.5, 1.6, 96, 20), ex(0.4), origine=[0, 0, -7.0]), 3, [1, 1, 1], "attache")
    a.ajouter(ob.galet(4.5, 6, 1, 0, 48).translate((0, 0, -3.0)), 0, c_tete, "culot")
    a.zone(
        bande([0, 0, 0.55 * long_corps], normer(np.array([0.8, h.uniform(-0.5, 0.5), 0.8])), h.uniform(4, 6)),
        couleur=c_tete,
        pieces=("corps", "bouton", "prise"),
    )

    s = a.rendre()
    famille = str(h.choice(fo.FAMILLES_RELIEF))
    periode, pente = h.uniform(*sv.PERIODE_RELIEF_MM), h.uniform(*PENTE_RELIEF)
    tour = 2 * np.pi * r_prise

    def hauteur(p):
        return fo.relief(famille, periode, pente, r_prise * np.arctan2(p[:, 1], p[:, 0]), p[:, 2], tour)[0]

    exact, normales = ob.mettre_en_relief(s, 1, hauteur)
    # Couchée : le culot et la bague touchent le plateau.
    couche = np.arcsin((r_tete + 1.4 - r_corps - 1.6) / (fin - 8))
    axe = np.array([np.cos(couche), 0, np.sin(couche)])
    # L'axe y local devient vertical, les pièces placées par `ex` sont donc sur le dessus.
    m = np.stack([[0, 1.0, 0], np.cross(axe, [0, 1.0, 0]), axe], 1)
    if m[2, 1] < 0:
        m[:, :2] *= -1
    s.v, s.n, exact, normales = s.v @ m.T, s.n @ m.T, exact @ m.T, normales @ m.T
    return scene(
        h,
        "w06",
        "cinq matières sur un objet long : relief contre lisse, bouton proche et minoritaire, cavité en métal",
        [
            f"lampe de {fin + 7:.0f} mm, prise en relief « {famille} », période {periode:.2f} mm",
            "la prise en relief a la rugosité et la couleur du corps, le bouton a la couleur du corps",
            "le maillage donné n'a pas le relief",
        ],
        s,
        [
            Materiau("lisse", rugosite=r_lisse),
            Materiau("relief", rugosite=r_lisse),
            sv.dielectrique(r_bouton, "bouton"),
            sv.metal(gris, r_gris),
            sv.metal(colore, r_colore),
        ],
        base,
        haut,
        exact,
        normales,
    )


def w07(base, haut):
    """Jouet en plastique à engrenage, tour cannelée, cage, ailettes et lettres : tout d'une seule matière."""
    h = hasard(7)
    r_roue, dents_, h_roue = h.uniform(60, 67), int(h.integers(15, 21)), h.uniform(13, 17)
    r_tour, h_tour = h.uniform(24, 28), h.uniform(62, 72)
    c = sv.tirer_couleurs(h, 6, ecart=0.34)
    a = ob.Atelier()
    n = dents_
    t = np.arange(n) * 2 * np.pi / n
    pas = 2 * np.pi / n
    coins = [
        (r, x + k * pas) for x in t for r, k in ((r_roue - 7, 0.0), (r_roue, 0.12), (r_roue, 0.42), (r_roue - 7, 0.54))
    ]
    roue = shapely.Polygon([(r * np.cos(x), r * np.sin(x)) for r, x in coins])
    a.ajouter(ob.plaque(roue, h_roue, 1.6, 0.9, 7), 0, c[0], "roue")
    # Plots et trous sur la roue.
    for i in range(10):
        x = 2 * np.pi * i / 10 + 0.2
        q = 0.70 * r_roue * np.array([np.cos(x), np.sin(x)])
        if i % 5 == 4:
            continue
        a.ajouter(ob.galet(5.0, 5.0, 0, 1.0, 56).translate((*q, float(h_roue - 0.5))), 0, c[1 + i % 3], "plots")
    # Tour cannelée, trouée de part en part, ailettes et filet en hélice.
    u = np.linspace(0, 2 * np.pi, 480, endpoint=False)
    canneles = int(h.integers(11, 16))
    profil = shapely.Polygon(
        (r_tour - 1.8 * np.abs(np.cos(canneles * u / 2)) ** 6)[:, None] * np.c_[np.cos(u), np.sin(u)]
    )
    tour = ob.placer(ob.plaque(profil, h_tour, 3.0, 0.6, 8), origine=(0, 0, h_roue - 1))
    azimut = h.uniform(0, np.pi)
    d = np.array([np.cos(azimut), np.sin(azimut), 0])
    percage = ob.placer(ob.galet(9.5, 120, 0, 0, 96).translate((0, 0, -60)), d, origine=(0, 0, h_roue + 0.62 * h_tour))
    a.ajouter(ob.moins(tour, percage), 0, c[1], "tour")
    a.ajouter(
        ob.placer(
            ob.reunir(*(ob.anneau(9.5, 1.9, 96, 20).translate((0, 0, float(k * (r_tour - 0.6)))) for k in (-1, 1))),
            d,
            origine=(0, 0, h_roue + 0.62 * h_tour),
        ),
        0,
        c[2],
        "oeillets",
    )
    for k in range(5):
        z = h_roue + 5 + 5.4 * k
        a.ajouter(
            ob.galet(r_tour + 6.5, 2.4, 0.8, 0.8, 160, 5).translate((0, 0, float(z))),
            0,
            c[3 if k % 2 else 1],
            "ailettes",
        )
    # Cage de tiges fines autour de la tour et anneau qui la ferme.
    r_cage, z_cage = r_tour + 14, h_roue + 0.62 * h_tour - 12
    for i in range(12):
        x = 2 * np.pi * i / 12
        e = np.array([np.cos(x), np.sin(x), 0])
        a.ajouter(ob.tige(r_cage * e + [0, 0, h_roue - 2], r_cage * e + [0, 0, z_cage], 1.5, 20), 0, c[4], "cage")
    a.ajouter(ob.anneau(r_cage, 2.4, 180).translate((0, 0, float(z_cage))), 0, c[4], "cage")
    # Chapeau à lettres et anse.
    z = h_roue - 1 + h_tour
    a.ajouter(ob.galet(r_tour + 3, 7, 1.5, 2.5, 160).translate((0, 0, float(z - 2))), 0, c[5], "chapeau")
    s_ = np.linspace(0, np.pi, 40)
    x = azimut + h.uniform(0.6, 2.4)
    e = np.array([np.cos(x), np.sin(x), 0])
    r_anse = h.uniform(15, 18)
    a.ajouter(
        ob.boudin(
            r_anse * np.cos(s_)[:, None] * e + (z + 4 + 1.15 * r_anse * np.sin(s_))[:, None] * [0, 0, 1.0], 3.4, 36
        ),
        0,
        c[0],
        "anse",
    )
    for i, lettre in enumerate(h.choice(list("ABCDEHKMNPRSUXZ"), n)):
        x = t[i] + 0.27 * pas
        e = np.array([np.cos(x), np.sin(x), 0])
        a.ajouter(
            ob.placer(
                ob.plaque(ob.texte(str(lettre), 8.0), 2.4, 0.4, 0.35),
                e,
                [-np.sin(x), np.cos(x), 0],
                (r_roue - 1.0) * e + [0, 0, h_roue / 2],
            ),
            0,
            c[1 + i % 5],
            "lettres",
        )
    # Motifs de couleur qui traversent les pièces.
    a.zone(
        bande([0, 0, h_roue], normer(np.array([h.uniform(-1, 1), h.uniform(-1, 1), 0.5])), h.uniform(7, 10)),
        couleur=c[2],
    )
    a.zone(
        bande(
            [0, 0, h_roue + 0.5 * h_tour], normer(np.array([h.uniform(-1, 1), h.uniform(-1, 1), 0.9])), h.uniform(4, 6)
        ),
        couleur=c[5],
    )
    s = a.rendre(2.2)
    milieu, demi = h.uniform(0.26, 0.46), h.uniform(0.05, 0.08)
    coins = rugosite_lisse(h, s, milieu, demi, (14.0, 30.0, 60.0))
    return scene(
        h,
        "w07",
        "une seule matière : six couleurs, pièces fines, cavités, rugosité variable (Q15)",
        [
            f"roue de {2 * r_roue:.0f} mm à {n} dents",
            f"rugosité lisse entre {milieu - demi:.3f} et {milieu + demi:.3f}",
            "bonne réponse : une seule matière",
        ],
        s,
        [Materiau("plastique", rugosite=round(float(milieu), 3), rugosite_variable=True)],
        base,
        haut,
        rugosite_coin=coins,
    )


def w08(base, haut):
    """Pot évasé rempli de crayons, d'un pinceau et d'une réglette."""
    h = hasard(8)
    r_bas, r_haut, hauteur = h.uniform(34, 38), h.uniform(45, 49), h.uniform(68, 78)
    paroi, exposant = h.uniform(3.4, 4.2), h.uniform(2.4, 3.4)
    dehors, dedans, laque = h.permutation(tirer_proches(h, 3, (0.12, 0.26)))
    gris = tirer_metal(h, sv.METAUX_GRIS)
    r_gris = round(float(h.uniform(0.18, 0.34)), 3)
    c1, c2, c3 = sv.tirer_couleurs(h, 3)
    a = ob.Atelier()
    contour = fo.superellipse(1.0, 1.0, exposant, 320)
    m = paroi / 2
    fond = paroi + 1.5
    ext = np.vstack(
        [
            fo.ligne([[0.6, 0], [r_bas - 3, 0]], 3.0),
            fo.conge((r_bas - 3, 3), 3, -90, 0)[1:],
            fo.ligne([[r_bas, 3], [r_haut, hauteur - m]], 1.5)[1:],
        ]
    )
    levre = fo.conge((r_haut - m, hauteur - m), m, 0, 180, 13)[1:]
    int_ = np.vstack(
        [
            fo.ligne([[r_haut - paroi, hauteur - m], [r_bas - paroi, fond + 6]], 1.5)[1:],
            fo.conge((r_bas - paroi - 6, fond + 6), 6, 0, -90, 9)[1:],
            fo.ligne([[r_bas - paroi - 6, fond], [0.6, fond]], 3.0)[1:],
        ]
    )
    forme = fo.coque(fo.tourner(np.vstack([ext, levre, int_]), contour), [0, 0, 0], [0, 0, fond])
    a.ajouter(ob.solide(forme.v, forme.f), 0, c1, "pot")
    # Nervures fines à l'extérieur, de la matière du dehors.
    for z in hauteur * np.array([0.14, 0.20, 0.26]):
        r = r_bas + (r_haut - r_bas) * (z - 3) / (hauteur - m - 3)
        u = np.linspace(0, 2 * np.pi, 16, endpoint=False)
        joint = fo.coque(
            np.stack([np.c_[(r + 1.3 * np.cos(x)) * contour, np.full(len(contour), z + 1.5 * np.sin(x))] for x in u]),
            boucle=True,
        )
        a.ajouter(ob.solide(joint.v, joint.f), 0, c1, "pot")
    profil = np.vstack(
        [
            fo.ligne([[r_haut - m - 0.05, hauteur + 5], [r_haut - m, hauteur - m], [r_bas - m, fond - m]], 2.0),
            [[0.6, fond - m]],
        ]
    )
    interieur = fo.coque(fo.tourner(profil[::-1], contour), [0, 0, fond - m], [0, 0, hauteur + 5])
    a.zone(ob.solide(interieur.v, interieur.f), matiere=1, pieces=("pot",))

    # Tiges penchées vers le bord, chacune dans son secteur.
    depart = h.uniform(0, 2 * np.pi)
    azimuts = depart + 2 * np.pi * np.arange(6) / 6 + h.uniform(-0.12, 0.12, 6)
    hexagone = shapely.Polygon(4.4 * np.c_[np.cos(np.arange(6) * np.pi / 3), np.sin(np.arange(6) * np.pi / 3)])
    norme = lambda x: (np.abs(np.cos(x)) ** exposant + np.abs(np.sin(x)) ** exposant) ** (-1 / exposant)

    def axe_tige(x, rayon):
        e = np.array([np.cos(x), np.sin(x), 0])
        p0 = 0.42 * (r_bas - paroi) * e + [0, 0, fond + 1.5]
        p1 = ((r_haut - paroi) * norme(x) - rayon - 0.6) * e + [0, 0, hauteur - m]
        return p0, normer(p1 - p0)

    for i, x in enumerate(azimuts):
        if i in (0, 2, 3):  # crayons : corps à six pans, virole, bout rond
            p0, d = axe_tige(x, 4.6)
            longueur = h.uniform(100, 122)
            corps = ob.plaque(hexagone, longueur, 0.6, 0.8)
            a.ajouter(ob.placer(corps, d, origine=p0), 2, (c1, c1, c2, c3)[i], "crayons")
            virole = ob.revolution(np.c_[np.r_[0, 4.8, 4.3, 4.8, 4.3, 4.8, 0], np.r_[0, 0, 3, 5.5, 8, 11, 11]], 72)
            a.ajouter(ob.placer(virole, d, origine=p0 + (longueur - 1) * d), 3, [1, 1, 1], "viroles")
            a.ajouter(
                ob.placer(ob.galet(4.1, 7, 0, 2.6, 64), d, origine=p0 + (longueur + 9.5) * d),
                2,
                (c2, c3, c3, c2)[i],
                "crayons",
            )
        elif i in (1, 4):  # manches ronds, fins, renflés au bout
            p0, d = axe_tige(x, 3.4)
            q = np.linspace(0, 1, 40)
            longueur = h.uniform(112, 132)
            r = 2.2 + 1.2 * np.sin(np.pi * q) ** 2 + 3.4 * np.exp(-(((q - 0.93) / 0.05) ** 2))
            a.ajouter(ob.boudin(p0 + longueur * q[:, None] * d, r, 32), 2, (c3, c2)[i == 4], "manches")
        else:  # réglette percée, à encoches
            p0, d = axe_tige(x, 2.0)
            longueur, larg = h.uniform(104, 116), 15.0
            forme_ = shapely.box(-larg / 2, 0, larg / 2, longueur).buffer(-2).buffer(2)
            encoches = [
                shapely.box(larg / 2 - (4.4 if k % 5 == 0 else 2.8), y - 1.1, larg / 2 + 1, y + 1.1)
                for k, y in enumerate(np.arange(longueur - 44, longueur - 6, 5.0))
            ]
            trou = shapely.Point(-2, longueur - 9).buffer(3.4)
            lame = ob.plaque(forme_.difference(shapely.unary_union([*encoches, trou])), 1.8, 0.35, 0.8)
            e = np.array([np.cos(x), np.sin(x), 0])
            z_ = normer(-(e - (e @ d) * d))
            a.ajouter(ob.placer(lame, z_, np.cross(d, z_), p0), 3, [1, 1, 1], "reglette")

    # Bandes de couleur obliques, sur le dehors comme sur le dedans, et sur les crayons.
    for k in range(2):
        n = normer(np.array([h.uniform(-1, 1), h.uniform(-1, 1), h.uniform(0.4, 0.9)]))
        a.zone(bande([0, 0, hauteur * (0.40 + 0.42 * k)], n, h.uniform(6, 9)), couleur=(c2, c3)[k])
    s = a.rendre()
    return scene(
        h,
        "w08",
        "récipient à deux matières proches de même couleur, tiges fines, bandes de couleur qui traversent",
        [
            f"pot de {2 * r_haut:.0f} mm de large et {hauteur:.0f} mm de haut, six tiges penchées",
            "dehors et dedans de mêmes couleurs, laque des tiges dans les couleurs du pot",
        ],
        s,
        [
            sv.dielectrique(float(dehors), "dehors"),
            sv.dielectrique(float(dedans), "dedans"),
            sv.dielectrique(float(laque), "laque"),
            sv.metal(gris, r_gris),
        ],
        base,
        haut,
    )


SCENES_VERDICT2 = {s.__name__: s for s in (w01, w02, w03, w04, w05, w06, w07, w08)}
