"""Les 12 scènes du lot de développement dev2, d01 à d12 : onze vrais modèles d'Objaverse et une jarre fabriquée ici.

Les frontières de matière suivent les pièces du modèle, donc les arêtes du maillage. Couleurs, textures et matières
d'origine ne servent pas : chaque pièce reçoit une matière et une couleur écrites ici. Une couleur peut varier à
l'intérieur d'une matière (veines, décor imprimé, pièces teintes) et ne fait jamais une frontière.

Longueurs en mm. Le relief fin est un vrai déplacement, absent du maillage donné aux méthodes (`gt/gt.ply`).
"""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from banc import relief
from banc.commun import normer, racine, synthetique
from banc.modele import Materiau, Scene, poser, repere
from banc.scenes import bruit_3d
from banc.scenes_realistes import GLTF_VERS_LOCAL, distance_au_bord, grille_revolution, souder_avec_normales

MODELES = json.loads((Path(__file__).parent / "modeles.json").read_text(encoding="utf-8"))["modeles"]
# Un seul rendu pour les 30 LED : sur la L40S, 2 à 3 fois plus rapide qu'une LED par rendu à 512 échantillons adaptatifs,
# pour un bruit médian plus faible sur les diélectriques. Le métal et la cire en demandent plus, les objets noirs moins.
REGLAGES = dict(blender="5.2", verite_par_tier=True, flou_brillant=1.0, ecretage_indirect=10.0)
ECHANTILLONS = dict(d06_lanterne=16384, d07_montre=32768, d11_bougeoir=32768, d10_manette=4096, d12_jarre=4096)
ECHANTILLONS_DEFAUT = 8192
FACE_EN_L_AIR = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])  # la direction -y du modèle passe vers le haut
BORD_RELIEF_MM = 1.0
TAILLE_BOUGEOIR = 195

NOIR = (0.030, 0.029, 0.028)
OR, LAITON, CUIVRE = (1.00, 0.71, 0.29), (0.89, 0.69, 0.33), (0.95, 0.64, 0.54)
ACIER, NICKEL, FER_NOIR = (0.56, 0.57, 0.58), (0.66, 0.61, 0.53), (0.16, 0.16, 0.17)


@dataclass
class Matiere(Materiau):
    """Materiau du banc, plus deux couches que `rendre_dev2.py` ajoute au rendu."""
    vernis: float = 0.0
    vernis_rugosite: float = 0.05
    anisotropie: float = 0.0


@dataclass
class Peau:
    """Habillage d'une pièce. `couleur` : valeur ou fonction des points. `rugosite` : fonction des points, sinon celle de
    la matière. `relief` : hauteur en fonction des points, des normales et des UV en mm. `rond` : arrondi de Phong."""
    matiere: str
    couleur: object = NOIR
    arete: float = 2.0
    relief: object = None
    rugosite: object = None
    rond: float = 0.75


# Lecture et maillage

def lire_modele(nom, separer=False):
    """Pièces d'un modèle, axe z vers le haut, dans ses unités. `separer` : une pièce par partie connexe."""
    scene = trimesh.load(synthetique() / "modeles" / f"{MODELES[nom]['uid']}.glb", force="scene", process=False)
    pieces = []
    for noeud in scene.graph.nodes_geometry:
        T, geo = scene.graph[noeud]
        g = scene.geometry[geo]
        v = trimesh.transform_points(np.asarray(g.vertices, float), T) @ GLTF_VERS_LOCAL.T
        n = relief.normer(np.asarray(g.vertex_normals, float) @ np.linalg.inv(T[:3, :3]) @ GLTF_VERS_LOCAL.T)
        f, uv = np.asarray(g.faces), getattr(g.visual, "uv", None)
        uv = np.zeros((len(v), 2)) if uv is None or len(uv) != len(v) else np.asarray(uv, float)
        groupes = parties(v, f) if separer else np.zeros(len(f), int)
        for k in range(groupes.max() + 1):
            i, fk = np.unique(f[groupes == k], return_inverse=True)
            pieces.append(dict(noeud=noeud, slot=g.visual.material.name, v=v[i], f=fk.reshape(-1, 3), n=n[i], uv=uv[i],
                               bas=v[i].min(0), haut=v[i].max(0)))
    return pieces


def parties(v, f):
    """Numéro de la partie connexe de chaque face, une fois les sommets confondus soudés."""
    s = relief.souder(v, f, np.ptp(v, axis=0).max() * 1e-5)[1]
    liens, n = np.r_[s[:, :2], s[:, 1:]], s.max() + 1
    groupe = connected_components(coo_matrix((np.ones(len(liens)), liens.T), (n, n)), directed=False)[1]
    return np.unique(groupe[s[:, 0]], return_inverse=True)[1]


def affiner(v, f, n, uv, arete, rond):
    """Coupe en deux les arêtes plus longues que `arete`, sans sommet pendant : à chaque tour, celles qui sont les plus
    longues de toutes leurs faces. Arrondi de Phong de `relief.subdiviser`, sauf sur les bords ouverts et les arêtes
    vives (sommets dédoublés), qui restent donc jointifs."""
    while True:
        e, ef = relief.aretes(f)
        a, b = v[e[:, 0]], v[e[:, 1]]
        longueur, voisines = np.linalg.norm(a - b, axis=1), np.bincount(ef.ravel(), minlength=len(e))
        ordre = (longueur + 1e-9 * np.arange(len(e)))[ef].argmax(1)
        votes = np.bincount(ef[np.arange(len(f)), ordre], minlength=len(e))
        if not (longueur > arete).any():
            return v, f, n, uv
        coupe = (longueur > arete) & (votes == voisines)
        a, b, na, nb, m = a[coupe], b[coupe], n[e[coupe, 0]], n[e[coupe, 1]], (a[coupe] + b[coupe]) / 2
        arrondi = m - (((m - a) * na).sum(1, keepdims=True) * na + ((m - b) * nb).sum(1, keepdims=True) * nb) / 2
        m = np.where(voisines[coupe, None] > 1, (1 - rond) * m + rond * arrondi, m)
        numero = len(v) + np.cumsum(coupe) - 1
        v, n = np.vstack([v, m]), np.vstack([n, relief.normer(na + nb)])
        nf, nuv = [f[~coupe[ef].any(1)]], [uv[~coupe[ef].any(1)]]
        for i in range(3):  # la face (p, q, r) coupée sur p-q donne (p, m, r) et (m, q, r)
            k = np.flatnonzero(coupe[ef[:, i]])
            tour = [i, (i + 1) % 3, (i + 2) % 3]
            (p, q, r), (up, uq, ur) = f[k][:, tour].T, uv[k][:, tour].transpose(1, 0, 2)
            milieu, um = numero[ef[k, i]], (up + uq) / 2
            nf += [np.c_[p, milieu, r], np.c_[milieu, q, r]]
            nuv += [np.stack([up, um, ur], 1), np.stack([um, uq, ur], 1)]
        f, uv = np.vstack(nf), np.concatenate(nuv)


def nettoyer(v, f, uv):
    """Retire les faces plates ou en double, que Blender refuserait."""
    aire = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)
    unique = np.zeros(len(f), bool)
    unique[np.unique(np.sort(f, 1), axis=0, return_index=True)[1]] = True
    garde = unique & (aire > 1e-7)
    return f[garde], uv[garde]


def accorder(v, f, n, angle=25.0):
    """Même règle que `accorder` dans `affinite_contexte/maillages.py`, recopiée car ce module demande torch : un coin dont la
    normale s'écarte de sa face de plus de `angle` degrés prend celle de la face, sur un sommet dédoublé. Rend aussi
    l'aire corrigée et l'aire totale."""
    g = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    aire = np.linalg.norm(g, axis=1)
    g = g / aire[:, None].clip(1e-20)
    faux = np.abs((n[f] * g[:, None]).sum(2)) < np.cos(np.radians(angle))
    i, j = np.nonzero(faux)
    neufs, f = v[f[i, j]], f.copy()
    f[i, j] = len(v) + np.arange(len(i))
    return np.vstack([v, neufs]), f, np.vstack([n, g[i]]), np.array([(aire * faux.mean(1)).sum(), aire.sum()]) / 2


def assembler(nom, piege, notes, pieces, matieres, base, haut, taille, azimut, rotation=np.eye(3)):
    """Scène posée sur le plateau à partir de couples (pièce, Peau) : mise à l'échelle, affinage, relief, étiquettes."""
    tout = np.vstack([p["v"] for p, _ in pieces]) @ rotation.T
    bas, etendue = tout.min(0), np.ptp(tout, axis=0)
    centre, echelle = np.r_[(bas + etendue / 2)[:2], bas[2]], taille / etendue.max()
    noms = [m.nom for m in matieres]
    lots, decal, corrige = [], 0, np.zeros(2)
    for p, peau in pieces:
        v, f, n, uv = souder_avec_normales((p["v"] @ rotation.T - centre) * echelle, p["f"], p["n"] @ rotation.T, p["uv"],
                                           tolerance=1e-3)
        f, uv = nettoyer(v, f, uv)
        v, f, n, aires = accorder(v, f, n)  # les normales de l'auteur du modèle, avant qu'elles arrondissent la forme
        corrige += aires
        v, f, n, uv = affiner(v, f, n, uv, peau.arete, peau.rond)
        exact = v
        if peau.relief:
            metrique = relief.uv_par_sommet(f, uv, len(v)) * (relief.echelle_uv(v, f, uv) if np.ptp(uv) else 0)
            poids = relief.rampe(distance_au_bord(v, f, BORD_RELIEF_MM), BORD_RELIEF_MM)
            exact = v + (peau.relief(v, n, metrique) * poids)[:, None] * n
            n = relief.normales_sommets(exact, f)
        ecart = len(v)
        exact, fr, n, _ = accorder(exact, f, n)  # rien ne doit dépasser l'angle dans ce qui est rendu
        v = np.vstack([v, v[f[fr >= ecart]]])
        f = fr
        i = noms.index(peau.matiere)
        c = peau.couleur(v[f].mean(1)) if callable(peau.couleur) else np.tile(peau.couleur, (len(f), 1))
        if matieres[i].metal:
            c = np.tile(matieres[i].couleur_metal, (len(f), 1))
        r = peau.rugosite(v)[f] if peau.rugosite else np.full(f.shape, matieres[i].rugosite)
        lots.append((exact, v, n, f + decal, np.full(len(f), i), c, r, uv_de_tour(v[f])))
        decal += len(v)
    exact, v, n, f, matiere, couleur, rugosite, uv = (np.concatenate(x) for x in zip(*lots))
    a = np.radians(azimut)
    tour = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1.0]])
    monde = poser(exact @ tour.T, base, haut)
    donne = poser(v @ tour.T, base, haut)
    variantes = [{"materiau": i, "textures": {}} for i in range(len(matieres))]
    return Scene(nom=nom, piege=piege, sommets=monde, faces=f, materiau_face=matiere, couleur_face=couleur,
                 materiaux=matieres, normales_sommets=n @ tour.T @ np.stack([*repere(haut), haut]), uv_coin=uv,
                 rugosite_coin=rugosite if any(m.rugosite_variable for m in matieres) else None,
                 maillage_donne=(donne + ((monde - donne) @ haut).mean() * haut, f), variantes=variantes,
                 variante_face=matiere, notes=[*notes, f"taille {taille:g} mm, azimut {azimut:g} degrés, {len(f)} faces",
                               f"normales du modèle remises d'accord avec la forme sur {corrige[0] / corrige[1]:.1%} de l'aire"],
                 echantillons=ECHANTILLONS.get(nom, ECHANTILLONS_DEFAUT), **REGLAGES)


def uv_de_tour(p):
    """UV par coin pour un métal brossé au tour autour de z : le reflet s'étire le long de u, en travers des rayures."""
    r, t = np.linalg.norm(p[..., :2], axis=-1), np.arctan2(p[..., 1], p[..., 0])
    t = t[:, :1] + np.mod(t - t[:, :1] + np.pi, 2 * np.pi) - np.pi
    return np.stack([p[..., 2] - r, 40 * t], -1) / 100


# Couleurs, rugosités et reliefs

def veines(axe, periode, graine):
    """Cernes d'un bois autour d'un axe, entre 0 et 1 : dents de scie déformées, plus des fibres le long de l'axe."""
    u = normer(np.array(axe, float))
    centre = np.random.default_rng(graine).normal(size=3) * 3 * periode

    def fonction(p):
        q = p - centre
        long = (q @ u)[:, None] * u
        aplati = q - 0.9 * long
        d = np.linalg.norm(q - long, axis=1) / periode + 0.22 * bruit_3d(aplati, graine, (12.0, 30.0))
        fibre = bruit_3d(q - 0.96 * long, graine + 1, (1.6, 3.5), 40)
        return np.clip(np.mod(d, 1) ** 1.6 * 0.8 + 0.1 + 0.10 * fibre, 0, 1)
    return fonction


def melange(t, a, b):
    """Couleur ou rugosité qui va de `a` à `b` selon t(p)."""
    a, b = np.array(a, float), np.array(b, float)
    return lambda p: a + (t(p)[:, None] if a.ndim else t(p)) * (b - a)


def carte(nom, taille, creux):
    """Relief d'une carte de hauteur ambientCG, plaquée selon les trois axes. `creux` : hauteur crête à creux en mm."""
    dossier = racine() / "materials" / "ambientcg" / nom
    h = np.asarray(Image.open(dossier / f"{nom}_2K-PNG_Displacement.png"), float)
    h = h[..., 0] if h.ndim == 3 else h
    p1, p99 = np.percentile(h, [1, 99])
    h = (h - h.mean()) * creux / (p99 - p1)

    def fonction(p, n, uv):
        w = np.abs(n) ** 4
        w = w / w.sum(1, keepdims=True)
        return sum(w[:, i] * relief.echantillonner(h, taille, p[:, a], p[:, b]) for i, (a, b) in
                   enumerate(((1, 2), (0, 2), (0, 1))))
    return fonction


def grumeau(longueur, amplitude, graine):
    """Relief isotrope lisse : bosses d'un plastique grainé ou d'un cuivre martelé."""
    return lambda p, n, uv: amplitude * np.clip(bruit_3d(p, graine, (longueur, 1.5 * longueur)), -2, 2)


# Scènes

def d01_masque(base, haut):
    t = veines((0.15, 1, 0.1), 9.0, 11)
    peau = Peau("bois_cire", melange(t, (0.46, 0.26, 0.12), (0.17, 0.075, 0.03)), arete=0.9,
                rugosite=melange(t, 0.60, 0.38))
    return assembler("d01_masque", "une seule matière qui varie : bois sculpté dont les veines changent teinte et brillant",
                     ["masque de bois ciré posé face en l'air, rugosité de 0,38 à 0,60 selon les veines (Q15)"],
                     [(p, peau) for p in lire_modele("masque")],
                     [Matiere("bois_cire", rugosite=0.49, rugosite_variable=True, rugosite_diffuse=0.3)], base, haut, 200,
                     290, FACE_EN_L_AIR)


def decor_theiere(p):
    """Décor de cobalt et de rouge sur fond blanc, imprimé sous l'émail."""
    p = p - [17.8, 0, 0]  # l'axe du corps n'est pas au milieu du modèle, à cause du bec
    t, z, r = np.arctan2(p[:, 1], p[:, 0]), p[:, 2], np.linalg.norm(p[:, :2], axis=1)
    c = np.tile([0.80, 0.79, 0.75], (len(p), 1))
    k = np.round(t / (np.pi / 4))
    x, y = (t - k * np.pi / 4) * 55, z - 47
    d, angle = np.hypot(x, y), np.arctan2(y, x)
    bleu, rouge = (0.02, 0.05, 0.30), (0.50, 0.03, 0.02)
    corps = r > 30
    c[corps & (d < 9 + 4 * np.cos(5 * angle))] = bleu
    c[corps & (d < 4)] = rouge
    c[corps & (np.abs(z - 27) < 2.5)] = bleu
    c[corps & (np.abs(z - 21.5) < 1)] = rouge
    c[corps & (np.abs(z - 68) < 1.5)] = bleu
    c[(r < 30) & (np.mod(r, 9) < 2.5)] = bleu
    c[r > 69] = bleu
    return c


def d02_theiere(base, haut):
    peau = Peau("porcelaine_emaillee", decor_theiere, arete=0.8,
                rugosite=lambda p: np.clip(0.14 + 0.05 * bruit_3d(p, 5, (18.0, 45.0)), 0.06, 0.26))
    return assembler("d02_theiere", "une seule matière qui varie : porcelaine émaillée à décor imprimé, émail usé par endroits",
                     ["décor de cobalt et de rouge sur blanc, rugosité de 0,06 à 0,26 par plaques d'usure (Q15)"],
                     [(p, peau) for p in lire_modele("theiere")],
                     [Matiere("porcelaine_emaillee", rugosite=0.14, rugosite_variable=True)], base, haut, 170, 35)


def d03_perceuse(base, haut):
    vert, noir, rouge = (0.02, 0.20, 0.09), NOIR, (0.50, 0.02, 0.02)

    def peau(p):
        bas, haut_ = p["bas"], p["haut"]
        if p["slot"].startswith("13"):
            return Peau("titane_dore", arete=1.0)
        if p["slot"].startswith("01"):
            if bas[1] > 37 or (haut_[1] > 40 and bas[1] > 20):
                return Peau("acier")
            if haut_[2] < -20 or bas[1] > 22:
                return Peau("plastique_satine", noir)
            if haut_[2] < 20 and bas[1] > 5 or bas[2] > 44:
                return Peau("plastique_satine", rouge)
            return Peau("caoutchouc", noir)
        teinte = {"02": vert, "03": (0.012, 0.09, 0.045), "09": (0.7, 0.7, 0.68), "14": (0.75, 0.42, 0.02)}
        return Peau("plastique_satine", teinte.get(p["slot"][:2], noir))
    return assembler("d03_perceuse", "même plastique en six couleurs, caoutchouc et plastique du même noir, deux métaux",
                     ["coque verte, batterie noire, gâchette rouge et étiquettes : un seul plastique satiné",
                      "poignée et dos en caoutchouc du même noir que la batterie",
                      "mandrin en acier, foret doré au nitrure de titane : deux métaux (Q14)"],
                     [(p, peau(p)) for p in lire_modele("perceuse", separer=True)],
                     [Matiere("plastique_satine", rugosite=0.33, plage_rugosite=(0.27, 0.39), usure=0.4, micro_grain=0.03),
                      Matiere("caoutchouc", rugosite=0.75, plage_rugosite=(0.68, 0.82), usure=0.4, micro_grain=0.12,
                              rugosite_diffuse=0.5),
                      Matiere("acier", metal=1.0, couleur_metal=ACIER, rugosite=0.28, anisotropie=0.4),
                      Matiere("titane_dore", metal=1.0, couleur_metal=(0.95, 0.68, 0.28), rugosite=0.22)],
                     base, haut, 195, 95)


def d04_sac(base, haut):
    grain = carte("Leather026", 45.0, 0.35)
    toile = lambda p, n, uv: relief.toile(uv[:, 0], uv[:, 1], 1.8, 0.45)
    bordeaux = (0.23, 0.025, 0.030)

    def peau(p):
        if p["slot"] == "metal":
            return None if "logo" in p["noeud"] else Peau("dore_poli", arete=1.0)
        if p["noeud"].startswith("zipper_") and p["slot"] == "straps":
            return Peau("nylon_tisse", NOIR, 0.4, toile)
        if p["slot"] in ("body", "zipper1", "straps"):
            return Peau("cuir_graine", NOIR if p["slot"] == "straps" else bordeaux, 0.8, grain)
    return assembler("d04_sac", "petites pièces éparses : clous dorés sur cuir, et deux matières du même noir",
                     ["cuir bordeaux et anses de cuir noir : une seule matière",
                      "bandes de fermeture en nylon tissé du même noir que les anses : une autre matière"],
                     [(p, peau(p)) for p in lire_modele("sac") if peau(p)],
                     [Matiere("cuir_graine", rugosite=0.42, plage_rugosite=(0.35, 0.49), usure=0.6, rugosite_diffuse=0.25),
                      Matiere("nylon_tisse", rugosite=0.62, rugosite_diffuse=0.5, sheen=0.5, sheen_rugosite=0.4),
                      Matiere("dore_poli", metal=1.0, couleur_metal=OR, rugosite=0.17, plage_rugosite=(0.12, 0.22),
                              usure=0.5)], base, haut, 200, 330)


def d05_bouilloire(base, haut):
    peaux = {"Body": Peau("laque_vernie", (0.015, 0.10, 0.36)), "Metal": Peau("acier_brosse"),
             "Hard_Rough_Plastic_Black": Peau("plastique_mat", NOIR), "Rubber": Peau("caoutchouc", NOIR),
             "Glass_Basic_White": Peau("plastique_depoli", (0.80, 0.80, 0.76)),
             "Glass_Basic_Red": Peau("plastique_depoli", (0.55, 0.03, 0.02))}
    return assembler("d05_bouilloire", "laque vernie, acier brossé, jauge en plastique dépoli, plastique et caoutchouc du même noir",
                     ["corps laqué sous vernis brillant, métal brossé au tour (reflet étiré)",
                      "poignée en plastique mat et joints en caoutchouc, de la même couleur"],
                     [(p, peaux[p["slot"]]) for p in lire_modele("bouilloire")],
                     [Matiere("laque_vernie", rugosite=0.35, vernis=1.0, vernis_rugosite=0.04),
                      Matiere("acier_brosse", metal=1.0, couleur_metal=ACIER, rugosite=0.30, anisotropie=0.75),
                      Matiere("plastique_mat", rugosite=0.55, plage_rugosite=(0.50, 0.60), usure=0.4, micro_grain=0.05),
                      Matiere("caoutchouc", rugosite=0.82, rugosite_diffuse=0.5),
                      Matiere("plastique_depoli", rugosite=0.28)],
                     base, haut, 205, 220)


def d06_lanterne(base, haut):
    creme, vert = (0.62, 0.53, 0.34), (0.025, 0.10, 0.075)
    cuir = carte("Leather026", 40.0, 0.30)

    def peau(p):
        s, noeud = p["slot"], p["noeud"]
        if s in ("grey", "dark_grey", "interior"):
            return Peau("email_peint", vert if s == "dark_grey" else creme)
        if s == "blinn2":
            return Peau("cuivre_martele", arete=0.6, relief=grumeau(8.0, 0.16, 6))
        if s in ("lightcap", "white"):
            return Peau("verre_opalin", (0.82, 0.80, 0.74))
        if s == "rusty":
            return Peau("caoutchouc", NOIR)
        if "handlerear" in noeud:
            return Peau("cuir", (0.20, 0.085, 0.030), 0.5, cuir)
        return Peau("laiton" if "side_thingy" in noeud or "studs" in s else "nickel")
    return assembler("d06_lanterne", "sept matières, trois métaux de couleurs différentes et des cadres fins",
                     ["tôle émaillée en deux couleurs : une seule matière", "cuivre martelé, laiton et nickel (Q14)",
                      "poignée arrière en cuir, lentille en verre opalin, joint de pied en caoutchouc"],
                     [(p, peau(p)) for p in lire_modele("lanterne")],
                     [Matiere("email_peint", rugosite=0.30, plage_rugosite=(0.23, 0.37), usure=0.7),
                      Matiere("nickel", metal=1.0, couleur_metal=NICKEL, rugosite=0.24, plage_rugosite=(0.18, 0.30), usure=0.5),
                      Matiere("cuivre_martele", metal=1.0, couleur_metal=CUIVRE, rugosite=0.27),
                      Matiere("laiton", metal=1.0, couleur_metal=LAITON, rugosite=0.35, plage_rugosite=(0.29, 0.41), usure=0.5),
                      Matiere("verre_opalin", rugosite=0.07),
                      Matiere("cuir", rugosite=0.55, plage_rugosite=(0.48, 0.62), usure=0.5, rugosite_diffuse=0.3),
                      Matiere("caoutchouc", rugosite=0.80, rugosite_diffuse=0.5)], base, haut, 200, 240)


def cadran(p):
    """Heures, minutes et liseré imprimés en noir sur un émail blanc."""
    d = (p[:, [0, 2]] - [0.0, 78.5]) / 53.2
    r, t = np.linalg.norm(d, axis=1), np.degrees(np.arctan2(d[:, 1], d[:, 0]))
    ecart = lambda pas: np.abs(np.mod(t + pas / 2, pas) - pas / 2)
    noir = (((r > 0.62) & (r < 0.84) & (ecart(30) < 2.4)) | ((r > 0.88) & (r < 0.94) & (ecart(6) < 0.8))
            | (np.abs(r - 0.87) < 0.008) | (np.abs(r - 0.95) < 0.008))
    return np.where(noir[:, None], (0.03, 0.03, 0.035), (0.80, 0.78, 0.72))


def d07_montre(base, haut):
    def peau(p):
        if p["slot"] == "Watch_Base_Metal":
            return Peau("acier" if p["bas"][2] > 320 else "or_use")
        return Peau("email", cadran, 0.5) if p["slot"] == "Watch_Face" else Peau("acier_bleui", arete=1.0)
    return assembler("d07_montre", "petites pièces : trois métaux de couleurs différentes et un cadran imprimé",
                     ["montre de gousset sans son verre, debout sur son couvercle ouvert", "boîtier en or, anneau et couronne "
                      "en acier, aiguilles en acier bleui : trois matières (Q14)", "heures imprimées sur l'émail : de la couleur"],
                     [(p, peau(p)) for p in lire_modele("montre", separer=True) if p["slot"] != "Glass"],
                     [Matiere("or_use", metal=1.0, couleur_metal=OR, rugosite=0.24, plage_rugosite=(0.17, 0.31), usure=0.8),
                      Matiere("acier", metal=1.0, couleur_metal=ACIER, rugosite=0.18),
                      Matiere("acier_bleui", metal=1.0, couleur_metal=(0.05, 0.09, 0.36), rugosite=0.25),
                      Matiere("email", rugosite=0.12)], base, haut, 175, 330)


def d08_tambour(base, haut):
    laque, brut, baguette = veines((0.05, 0, 1), 14.0, 21), veines((1, 0.3, 0), 7.0, 22), veines((0, 1, 0), 6.0, 23)
    miel = ((0.62, 0.42, 0.22), (0.40, 0.23, 0.10))
    peaux = {"base": Peau("bois_laque", melange(laque, (0.42, 0.10, 0.035), (0.13, 0.022, 0.010)), 1.0),
             "cross": Peau("peau_tendue", (0.70, 0.57, 0.38), 1.2, grumeau(4.0, 0.04, 8)), "black": Peau("fer_noirci"),
             "gold": Peau("laiton"), "stand": Peau("bois_brut", melange(brut, *miel), 1.0, rond=0.0),
             "stick": Peau("bois_brut", melange(baguette, *miel), 1.0)}
    pieces = lire_modele("tambour")
    caisse = next(p for p in pieces if p["slot"] == "base")  # ses deux fonds plats, cachés, crèveraient la peau
    normale = relief.normer(np.cross(*np.diff(caisse["v"][caisse["f"]], axis=1).transpose(1, 0, 2)))
    caisse["f"] = caisse["f"][np.abs(normale[:, 2]) < 0.95]
    return assembler("d08_tambour", "bois laqué contre bois brut, peau tendue, clous et ferrures éparses",
                     ["caisse en bois sous laque brillante, pied et baguettes en bois brut : deux matières",
                      "clous et rosace en fer noirci, anneau en laiton (Q14)"],
                     [(p, peaux[p["slot"]]) for p in pieces],
                     [Matiere("bois_laque", rugosite=0.45, vernis=1.0, vernis_rugosite=0.07),
                      Matiere("bois_brut", rugosite=0.72, rugosite_diffuse=0.4),
                      Matiere("peau_tendue", rugosite=0.52, sss=0.4, sss_rayon_mm=(2.0, 1.2, 0.7), rugosite_diffuse=0.3),
                      Matiere("fer_noirci", metal=1.0, couleur_metal=FER_NOIR, rugosite=0.42, plage_rugosite=(0.36, 0.48),
                              usure=0.6),
                      Matiere("laiton", metal=1.0, couleur_metal=LAITON, rugosite=0.18)], base, haut, 235, 335)


def d09_radio(base, haut):
    bois, ivoire = veines((1, 0.05, 0.08), 11.0, 31), (0.66, 0.58, 0.42)
    toile = lambda p, n, uv: relief.toile(p[:, 0], p[:, 2], 2.0, 0.55)
    peaux = {"Wood": Peau("noyer_cire", melange(bois, (0.27, 0.12, 0.045), (0.075, 0.028, 0.012)), 1.0, rond=0.0),
             "Speaker": Peau("tissu", (0.52, 0.44, 0.30), 0.4, toile, rond=0.0), "Copper": Peau("laiton_poli"),
             "Channels": Peau("plastique_brillant", ivoire, rond=0.0), "Buttons": Peau("plastique_satine", (0.35, 0.02, 0.02)),
             "Back": Peau("plastique_satine", (0.09, 0.05, 0.03), 6.0, rond=0.0),
             "Normal": Peau("plastique_satine", ivoire), "White-Plastic": Peau("plastique_satine", ivoire)}
    return assembler("d09_radio", "grandes zones et cadres fins, deux plastiques du même ivoire, tissu de haut-parleur",
                     ["cadre et boutons satinés, façade de réglage brillante : même ivoire, deux matières",
                      "caisse en noyer ciré, toile de haut-parleur en vrai relief, filets de laiton",
                      "grille de métal du modèle retirée devant la toile"],
                     [(p, peaux[p["slot"]]) for p in lire_modele("radio") if p["slot"] in peaux],
                     [Matiere("noyer_cire", rugosite=0.60, rugosite_diffuse=0.2),
                      Matiere("tissu", rugosite=0.80, rugosite_diffuse=0.6, sheen=0.4, sheen_rugosite=0.5),
                      Matiere("laiton_poli", metal=1.0, couleur_metal=LAITON, rugosite=0.18, plage_rugosite=(0.13, 0.23),
                              usure=0.4),
                      Matiere("plastique_brillant", rugosite=0.08),
                      Matiere("plastique_satine", rugosite=0.34, plage_rugosite=(0.29, 0.39), usure=0.4, micro_grain=0.03)],
                     base, haut, 210, 340)


def d10_manette(base, haut):
    rouge = (0.52, 0.018, 0.018)
    peau = lambda p: Peau("plastique_graine" if "Pitted" in p["slot"] else "plastique_lisse",
                          rouge if "Red" in p["slot"] else NOIR, 0.7 if "Pitted" in p["slot"] else 1.5,
                          grumeau(1.8, 0.035, 9) if "Pitted" in p["slot"] else None)
    return assembler("d10_manette", "deux matières et deux couleurs qui se croisent : grainé ou lisse, noir ou rouge",
                     ["socle noir et boule rouge en plastique grainé, plaque noire et boutons rouges en plastique lisse",
                      "la couleur seule donne deux groupes faux"],
                     [(p, peau(p)) for p in lire_modele("manette")],
                     [Matiere("plastique_graine", rugosite=0.50, plage_rugosite=(0.44, 0.56), usure=0.4),
                      Matiere("plastique_lisse", rugosite=0.12, plage_rugosite=(0.08, 0.16), usure=0.3)], base, haut, 190, 0)


def d11_bougeoir(base, haut):
    pieces = [p for p in lire_modele("bougeoir") if p["slot"] in ("candles", "candlestick", "Coated_Glossy")]
    tout = np.vstack([p["v"] for p in pieces])
    centre = np.r_[(tout.min(0) + tout.max(0))[:2] / 2, tout[:, 2].min()]
    meches = [(p["bas"] + p["haut"]) / 2 for p in lire_modele("bougeoir", separer=True) if p["slot"] == "Composite_Rubber"]
    meches = (np.array(meches) - centre) * TAILLE_BOUGEOIR / np.ptp(tout, axis=0).max()
    teintes = np.array([(0.80, 0.70, 0.50), (0.42, 0.025, 0.020), (0.80, 0.70, 0.50)])

    def cire(p):
        """Teinte de la bougie la plus proche, parmi celles qui montent assez haut."""
        ecart = np.linalg.norm(p[:, None, :2] - meches[:, :2], axis=-1) + 1e3 * (p[:, 2:] > meches[:, 2] + 3)
        return teintes[ecart.argmin(1)]
    peaux = {"candles": Peau("cire", cire, 0.8), "candlestick": Peau("laiton_patine"), "Coated_Glossy": Peau("laiton_patine")}
    return assembler("d11_bougeoir", "cire translucide en deux couleurs sur un laiton patiné",
                     ["deux bougies ivoire et une rouge : une seule cire, avec diffusion sous la surface"],
                     [(p, peaux[p["slot"]]) for p in pieces],
                     [Matiere("cire", rugosite=0.42, plage_rugosite=(0.36, 0.48), usure=0.4, sss=0.7,
                              sss_rayon_mm=(4.0, 2.4, 1.4)),
                      Matiere("laiton_patine", metal=1.0, couleur_metal=LAITON, rugosite=0.30, plage_rugosite=(0.22, 0.38),
                              usure=0.9)], base, haut, TAILLE_BOUGEOIR, 0)


def d12_jarre(base, haut):
    """Poterie noire sur noir : le motif ne se voit que par le poli. Rugosités 0,24, 0,44 et 0,66, même couleur."""
    s = np.linspace(0, 1, 300)
    dehors = np.c_[np.interp(s, [0, 0.12, 0.45, 0.75, 0.88, 1], [38, 56, 76, 52, 36, 42]), 130 * s]
    k = np.ones(25) / 25
    dehors[12:-12] = np.stack([np.convolve(dehors[:, i], k, "valid") for i in (0, 1)], 1)
    bord = dehors[-1] + 2.5 * np.c_[np.cos(np.linspace(0, np.pi, 12)) - 1, np.sin(np.linspace(0, np.pi, 12))]
    dedans = dehors[::-1] - [5.0, 0]
    dedans = dedans[dedans[:, 1] > 6]
    fond = lambda r, z: np.c_[np.linspace(0, r, 70), np.full(70, z)]
    profil = np.vstack([fond(dehors[0, 0], 0)[:-1], dehors, bord[1:-1], dedans, fond(dedans[-1, 0], 6)[::-1][1:]])
    pas = np.r_[0, np.cumsum(np.linalg.norm(np.diff(profil, axis=0), axis=1))]
    fin = np.linspace(0, pas[-1], int(pas[-1] / 0.55))
    profil = np.c_[np.interp(fin, pas, profil[:, 0]), np.interp(fin, pas, profil[:, 1])]
    v, f = grille_revolution(profil, 840)[:2]
    c = v[f].mean(1)
    n = relief.normer(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]))
    r, z, t = np.hypot(c[:, 0], c[:, 1]), c[:, 2], np.arctan2(c[:, 1], c[:, 0]) / (2 * np.pi)
    exterieur = ((n[:, :2] * c[:, :2]).sum(1) > 0) & (z > 0.5)
    x, y = np.mod(t * 9, 1), (z - 52) / 44
    motif = (y > 0) & (y < 1) & ((y < 0.12) | (y > 0.88) | (np.abs(x - y) < 0.10) | ((x > 0.55) & (np.abs(y - 0.35) < 0.10))
                                 | ((x < 0.45) & (np.abs(y - 0.65) < 0.10)))
    matiere = np.where(exterieur & (z > 24), np.where(motif, 1, 0), 2)
    ocre = exterieur & (z > 104) & (z < 114)
    couleur = np.where(ocre[:, None], (0.30, 0.055, 0.020), (0.045, 0.040, 0.036))
    matieres = [Matiere("terre_polie", rugosite=0.24), Matiere("terre_mate", rugosite=0.44, rugosite_diffuse=0.3),
                Matiere("terre_brute", rugosite=0.66, rugosite_diffuse=0.5)]
    return Scene(nom="d12_jarre", piege="matières proches (écarts de rugosité de 0,20 et 0,22) de la même couleur",
                 sommets=poser(v, base, haut), faces=f, materiau_face=matiere, couleur_face=couleur, materiaux=matieres,
                 normales_sommets=relief.normales_sommets(v, f) @ np.stack([*repere(haut), haut]),
                 uv_coin=np.zeros((len(f), 3, 2)), variantes=[{"materiau": i, "textures": {}} for i in range(3)],
                 variante_face=matiere, notes=["motif mat sur fond poli, pied et intérieur en terre brute, même noir",
                                               "bande d'ocre sur la terre polie : de la couleur, pas une matière",
                                               f"jarre de révolution de 130 mm, {len(f)} faces"], echantillons=ECHANTILLONS["d12_jarre"],
                 **REGLAGES)


SCENES_DEV2 = {s.__name__: s for s in (d01_masque, d02_theiere, d03_perceuse, d04_sac, d05_bouilloire, d06_lanterne,
                                       d07_montre, d08_tambour, d09_radio, d10_manette, d11_bougeoir, d12_jarre)}
