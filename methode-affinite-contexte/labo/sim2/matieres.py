"""Substances, finitions et états, et la règle qui dit quand deux zones sont deux matières.

Règle de vérité (consignes du propriétaire du projet du 2026-12-26, `PROJET.md` P1) :

1. Une matière est une **substance** : elle garde la même étiquette brute, polie, brossée, rayée, usée ou sale, et dans toutes ses couleurs.
2. **Métaux** : la substance est la couleur de son reflet. Deux finitions d'un même métal sont une matière, même avec une limite nette. Deux métaux ne cohabitent dans une scène que si la
   teinte ou le niveau de leur reflet diffère plus que ce qu'un état peut changer.
3. **Non-métaux** : leur reflet a presque toujours la même force, donc seules la brillance et la trame les distinguent. Bois, pierre, cuir et céramique gardent une étiquette sous tous
   leurs polis. Les autres ne cohabitent que si leur profil de reflet ou leur relief visible diffère nettement (`separables`). Un état garde la même étiquette, mais il se reconnaît : il est local, progressif, filaire ou taché. Une grande plage nette et uniforme
   d'une autre brillance n'est jamais un état d'un non-métal lisse, car la même mesure serait alors deux plastiques.
4. Exception à 3 : une limite nette de brillance reste la même matière si la **même trame visible** passe des deux côtés (cuir ciré par endroits, bois à moitié verni d'huile).
5. Ce qui cache la substance (peinture écaillée, rouille épaisse) n'est pas fabriqué comme un état. Une couche posée à dessein, comme une laque, est une autre substance.

Le même texte sert de contrôle : `tests/test_usine.py` vérifie qu'aucune scène ne contredit la règle.
"""

import math
import zlib
from functools import lru_cache

from labo.sim2.banque import VARIANTES, Fiches

F0_ORD = 0.04

# Réflectance à incidence normale (linéaire). Sources : https://physicallybased.info, et `METAUX` de `simulateur.py`
METAUX = {
    "acier": (0.56, 0.57, 0.58), "aluminium": (0.91, 0.92, 0.92), "argent": (0.97, 0.96, 0.92), "chrome": (0.55, 0.555, 0.555), "nickel": (0.66, 0.61, 0.53), "titane": (0.54, 0.50, 0.45),
    "fer_noirci": (0.17, 0.17, 0.18), "etain": (0.72, 0.70, 0.66), "or": (1.0, 0.78, 0.34), "or_rose": (0.98, 0.70, 0.55), "laiton": (0.89, 0.69, 0.33), "laiton_pale": (0.89, 0.79, 0.45),
    "bronze": (0.71, 0.49, 0.32), "cuivre": (0.95, 0.64, 0.54), "acier_bleui": (0.20, 0.25, 0.42), "titane_dore": (0.80, 0.62, 0.30),
}

POIDS_METAUX = {"acier": 4, "aluminium": 4, "chrome": 2, "nickel": 1.5, "etain": 1, "argent": 1, "titane": 1, "fer_noirci": 1.5, "laiton": 1.5, "laiton_pale": 0.7, "cuivre": 1, "bronze": 1, "or": 1, "or_rose": 0.5,
                "acier_bleui": 0.5, "titane_dore": 0.5}  # les vrais objets sont surtout en métal gris

# Pour chaque sorte de non-métal : substance des tuiles, rugosité, F0, sheen, vernis, translucidité, tuiles possibles (rien : lisse), part sans tuile
SORTES = {
    "plastique_brillant": dict(sur="plastique", r=(0.06, 0.22), f0=(0.036, 0.055), tuiles=("plastique_lisse", "peau_orange", "stries"), lisse=0.6, sss=0.15),
    "plastique_satine": dict(sur="plastique", r=(0.22, 0.45), f0=(0.036, 0.052), tuiles=("plastique_vdi", "soft_touch", "impression_3d", "strie"), lisse=0.5, sss=0.1),
    "plastique_mat": dict(sur="plastique", r=(0.45, 0.8), f0=(0.034, 0.05), tuiles=("plastique_vdi", "gaufre", "moletage_droit", "moletage_croise", "picots", "impression_3d"), lisse=0.25),
    "caoutchouc": dict(sur="caoutchouc", r=(0.45, 0.9), f0=(0.03, 0.045), sigma=(0.1, 0.6), tuiles=("picots_caoutchouc", "chevrons_caoutchouc", "strie", "gaufre", "soft_touch"), lisse=0.4),
    "mousse": dict(sur="mousse", r=(0.6, 0.95), f0=(0.028, 0.042), sigma=(0.2, 0.8), tuiles=("mousse_eva", "mousse_cellules", "liege"), lisse=0.1),
    "cuir_lisse": dict(sur="cuir", r=(0.25, 0.55), f0=(0.035, 0.05), tuiles=("cuir_lisse", "cuir_grain_fin", "simili"), lisse=0.05),
    "cuir_graine": dict(sur="cuir", r=(0.3, 0.65), f0=(0.035, 0.05), tuiles=("cuir_grain_gros", "cuir_grain_fin", "cuir_craquele", "crocodile", "cuir_perfore"), lisse=0.0),
    "cuir_verni": dict(sur="cuir", r=(0.4, 0.6), f0=(0.035, 0.05), vernis=(0.8, 1.0), tuiles=("cuir_lisse", "cuir_grain_fin"), lisse=0.4),
    "daim": dict(sur="cuir", r=(0.8, 1.0), f0=(0.02, 0.035), sigma=(0.4, 1.0), sheen=(0.15, 0.6), tuiles=("daim", "nubuck"), lisse=0.0),
    "tissu": dict(sur="tissu", r=(0.6, 0.98), f0=(0.025, 0.045), sigma=(0.2, 0.9), sheen=(0.0, 0.4), tuiles=(
        "toile", "serge", "denim", "chevron_tisse", "deux_couleurs", "natte", "ripstop", "cordura", "nid_abeille", "sangle", "gros_grain", "galon_tresse", "jersey", "maille_envers", "cote_1x1",
        "cote_2x2", "torsade", "mesh_trous", "mesh_losange", "knit_jacquard", "maille_chaine", "resille", "matelasse", "broderie", "treillis", "corde", "vannerie"), lisse=0.0),
    "tissu_duveteux": dict(sur="tissu", r=(0.8, 1.0), f0=(0.02, 0.035), sigma=(0.4, 1.0), sheen=(0.2, 0.8), tuiles=("velours", "velours_cotele", "feutre", "polaire", "eponge", "bouillonne"), lisse=0.0),
    "satin": dict(sur="tissu", r=(0.28, 0.5), f0=(0.035, 0.05), tuiles=("satin_tisse", "ripstop"), lisse=0.0),
    "bois_brut": dict(sur="bois", r=(0.5, 0.85), f0=(0.03, 0.045), sigma=(0.1, 0.5), tuiles=("bois_pores", "bois_brosse"), lisse=0.0),
    "bois_cire": dict(sur="bois", r=(0.25, 0.45), f0=(0.035, 0.05), tuiles=("bois_pores",), lisse=0.0),
    "bois_verni": dict(sur="bois", r=(0.4, 0.6), f0=(0.035, 0.05), vernis=(0.8, 1.0), tuiles=("bois_pores",), lisse=0.0),
    "papier": dict(sur="papier", r=(0.6, 1.0), f0=(0.03, 0.045), sigma=(0.2, 0.7), tuiles=("papier", "carton_ondule"), lisse=0.1),
    "email": dict(sur="ceramique", r=(0.04, 0.15), f0=(0.042, 0.062), tuiles=("peau_orange", "craquelure_email", "ceramique_tournee"), lisse=0.5),
    "terre_cuite": dict(sur="ceramique", r=(0.6, 0.98), f0=(0.03, 0.042), sigma=(0.3, 0.9), tuiles=("ceramique_tournee", "pierre_grenue"), lisse=0.2),
    "pierre_polie": dict(sur="pierre", r=(0.1, 0.35), f0=(0.035, 0.055), tuiles=("pierre_grenue",), lisse=0.4),
    "pierre_brute": dict(sur="pierre", r=(0.55, 1.0), f0=(0.03, 0.045), sigma=(0.3, 0.9), tuiles=("pierre_grenue", "beton"), lisse=0.0),
    "laque": dict(sur="plastique", r=(0.05, 0.3), f0=(0.038, 0.055), vernis=(0.0, 1.0), tuiles=("peau_orange",), lisse=0.5),
    "verre": dict(sur="verre", r=(0.03, 0.09), f0=(0.038, 0.05), tuiles=(), lisse=1.0),
    "ecorce": dict(sur="ecorce", r=(0.6, 1.0), f0=(0.028, 0.042), sigma=(0.3, 0.9), tuiles=(), lisse=0.0),
    "terre": dict(sur="terre", r=(0.8, 1.0), f0=(0.025, 0.04), sigma=(0.4, 1.0), tuiles=(), lisse=0.0),
    "cire": dict(sur="plastique", r=(0.2, 0.5), f0=(0.032, 0.042), tuiles=("plastique_lisse", "soft_touch"), lisse=0.5, sss=1.0),
}
PAR_THEME = {  # poids des substances selon le genre d'objet
    "usage": dict(metal=3.0, plastique_brillant=2, plastique_satine=2, plastique_mat=2, caoutchouc=1.5, laque=1.5, bois_verni=0.5, bois_cire=0.5, email=0.7, cuir_lisse=0.4, tissu=0.5, mousse=0.3, cire=0.2, verre=0.25),
    "metal": dict(metal=8.0, plastique_mat=1, caoutchouc=0.8, laque=0.7, bois_cire=0.4, email=0.3),
    "cuisine": dict(metal=2.5, email=2.5, terre_cuite=1.5, plastique_brillant=1, plastique_satine=0.8, bois_cire=0.8, bois_brut=0.6, pierre_polie=0.6, laque=0.5, cire=0.2, verre=0.7),
    "textile": dict(tissu=5, tissu_duveteux=2, satin=1, cuir_lisse=1, cuir_graine=1.2, daim=0.8, metal=0.8, plastique_satine=0.6, caoutchouc=0.3, mousse=0.3, cuir_verni=0.3),
    "jouet": dict(plastique_brillant=3, plastique_satine=2.5, plastique_mat=1.5, laque=1, bois_verni=0.7, bois_brut=0.6, caoutchouc=1, tissu_duveteux=0.8, tissu=0.5, metal=0.6, mousse=0.5, cire=0.3),
    "bois": dict(ecorce=0.6, bois_brut=2, bois_cire=2, bois_verni=1.5, metal=1.2, laque=0.8, cuir_lisse=0.5, tissu=0.6, plastique_satine=0.4),
    "pierre": dict(ecorce=0.7, terre=0.9, pierre_polie=2, pierre_brute=2.5, terre_cuite=1.5, email=0.8, metal=0.8, bois_brut=0.3, laque=0.3),
    # Loi v3 : des familles de non-métaux qui se touchent rarement ailleurs. Une pierre à côté d'un autre non-métal n'existait que dans 7 % des scènes
    "croise": dict(metal=1.0, pierre_polie=1.6, pierre_brute=1.0, plastique_brillant=0.7, plastique_satine=0.9, plastique_mat=0.7, laque=1.2, email=1.0, terre_cuite=1.0, caoutchouc=1.0, cuir_lisse=0.8,
                   bois_cire=0.8, bois_verni=0.6, bois_brut=0.6, papier=0.9, cire=0.9, mousse=0.6, tissu=0.9),
    "tout": dict(metal=2.5, **{k: 0.4 if k in ("verre", "terre", "ecorce") else 1.0 for k in SORTES}),
}
RELIEFS_METAL = {"brosse_droit": 0.3, "brosse_circulaire": 0.5, "tourne": 0.3, "fraise": 0.35, "sable": 0.35, "martele": 0.25, "fonderie": 0.45, "tole_gaufree": 0.25, "guilloche": 0.2, "moletage_croise": 0.3,
                 "moletage_droit": 0.3}


@lru_cache(64)
def _tuile(origine, nom, graine, n=1024):
    if origine == "texture":
        from labo.sim2.textures import charger

        return charger(nom, n)
    if origine == "etat":
        from labo.sim2.etats import fabriquer
    else:
        from labo.sim2.reliefs import fabriquer
    return fabriquer(nom, graine, n)


def tuile(ref):
    """`ref` : (origine, nom, graine), la recette d'une tuile."""
    return _tuile(*ref)


def pente_vue(ref, pas):
    """Pentes que l'image résout, et variance de celles qu'elle ne résout pas."""
    return Fiches.lire(ref, "vue", pas), Fiches.lire(ref, "fin", pas)


@lru_cache(8)
def _textures(substance, genre):
    from labo.sim2.textures import noms

    return tuple(sorted(noms(substance=substance, genre=genre)))


def _reliefs(sur, genre):
    from labo.sim2.reliefs import NOMS

    return [k for k, (g, s, _) in NOMS.items() if g == genre and sur in s]


def tirer_tuile(alea, sur, choix=None, part_texture=0.45):
    """Une tuile de relief pour cette substance : vraie texture libre, ou motif fabriqué."""
    from labo.sim2.reliefs import NOMS

    vraies = _textures(sur, "relief")
    if vraies and (alea.random() < part_texture or not _reliefs(sur, "relief")):
        return ("texture", alea.choice(vraies), 0)
    choix = [c for c in (choix or _reliefs(sur, "relief")) if c in NOMS] or _reliefs(sur, "relief")
    return ("relief", alea.choice(choix), alea.randrange(VARIANTES))


# Loi v6 (E190) : des couples voisins où la vérité est sûre. Métaux rangés par couleur, matières lisses que seul l'éclat distingue, étoffes que seule la trame ou le poil distingue
TEINTES_METAL = {"gris": ("acier", "aluminium", "argent", "chrome", "nickel", "titane", "etain", "fer_noirci"), "jaune": ("laiton", "laiton_pale", "or", "titane_dore"), "rouge": ("cuivre", "bronze", "or_rose"), "bleu": ("acier_bleui",)}
ECLATS = ("plastique_brillant", "plastique_satine", "plastique_mat", "caoutchouc", "laque", "mousse")
ETOFFES = ("tissu", "tissu", "tissu", "tissu_duveteux", "daim", "satin")


def substance(alea, sorte, pas, metal=None):
    """Une matière neuve, avant tout état. `sorte` : « metal » ou une clé de `SORTES`. `metal` : ce métal-là."""
    m = {"sorte": sorte, "w2": 0.0, "ratio2": 1.0, "sigma": 0.0, "sheen": 0.0, "sheen_r": 0.4, "vernis": 0.0, "vernis_r": 0.06, "aniso": 0.0, "fond": 0.0, "sss_mm": 0.0, "A": None, "finitions": 0}
    if sorte == "metal":
        nom = metal or alea.choices(list(POIDS_METAUX), list(POIDS_METAUX.values()))[0]
        k = alea.uniform(0.35, 1.02)  # du métal terni au métal net. Le corps de `moka_pot` renvoie 0,36 à 0,57, ses nervures 0,98 (E079)
        m |= {"nom": nom, "sur": "metal", "metal": 1.0, "f0": [min(0.98, max(0.04, k * x * alea.uniform(0.94, 1.06))) for x in METAUX[nom]], "r": math.exp(alea.uniform(math.log(0.08), math.log(0.6)))}
        if alea.random() < 0.6:
            g = alea.choices(sorted(RELIEFS_METAL), [1.0] * len(RELIEFS_METAL))[0]
            m["A"] = ("relief", g, alea.randrange(VARIANTES)) if alea.random() < 0.6 else tirer_tuile(alea, "metal")
            if g.startswith("brosse") or g in ("tourne", "fraise"):
                m["aniso"], m["r"] = alea.uniform(0.3, 0.8), max(m["r"], 0.2)
        elif alea.random() < 0.25:
            m["aniso"] = alea.uniform(0.2, 0.7)
        if alea.random() < 0.3 and METAUX[nom][0] > 0.25:
            m["fond"] = math.exp(alea.uniform(math.log(0.015), math.log(0.4)))  # fonte, sablage, oxyde : une part repart dans toutes les directions
        if alea.random() < 0.35:
            m["finitions"] = alea.choice([2, 2, 3])  # le même métal poli ici, brossé ou mat là, avec une limite nette
        if alea.random() < 0.65:  # un pic et une large base, comme sur les vraies photos de `moka_pot`
            m["w2"], m["ratio2"] = alea.uniform(0.1, 0.6), alea.uniform(1.4, 4.0)
        return m
    s = SORTES[sorte]
    u = lambda c, d=0.0: alea.uniform(*s[c]) if c in s else d
    m |= {"nom": sorte, "sur": s["sur"], "metal": 0.0, "f0": [u("f0")] * 3, "r": u("r"), "sigma": u("sigma"), "sheen": u("sheen"), "fond": 1.0}
    if m["sheen"]:
        m["sheen_r"] = alea.uniform(0.3, 0.7)
    if s.get("vernis"):
        m["vernis"], m["vernis_r"] = u("vernis"), alea.uniform(0.04, 0.2)
    if alea.random() < s.get("sss", 0.03):
        m["sss_mm"] = math.exp(alea.uniform(math.log(0.3), math.log(4)))
    if alea.random() >= s["lisse"]:
        m["A"] = tirer_tuile(alea, s["sur"], s["tuiles"], 0.0 if sorte in ("caoutchouc",) and alea.random() < 0.5 else 0.45)
        if m["A"][1] == "stries":
            m["A"] = ("relief", "strie", m["A"][2])
    if sorte == "verre":
        m["verre"] = alea.uniform(0.8, 0.96)
    if alea.random() < 0.45:  # `rock` et les deux sphères de MARTINE ont aussi deux lobes, de rugosités dans un rapport de 1,2 à 3
        m["w2"], m["ratio2"] = alea.uniform(0.1, 0.7), alea.uniform(1.4, 3.2)
    if m["A"] and m["sur"] in NATURELLES and pente_vue(m["A"], pas)[0] > 0.05 and alea.random() < 0.3:
        m["finitions"] = 2  # même grain, lustré ici et mat là
    return m


ANGLES = (0, 3, 6, 10, 15, 21, 28, 38)


def profil(m, pas, r=None):
    """Reflet moyen selon l'angle, en logarithme, tel que l'image le montre : le relief trop fin pour elle ne fait qu'élargir le lobe."""
    r = m["r"] if r is None else r
    fin = pente_vue(m["A"], pas)[1] if m["A"] else 0.0
    s = []
    for t in ANGLES:
        c2 = math.cos(math.radians(t)) ** 2
        D = lambda a: a * a / (math.pi * (c2 * (a * a - 1) + 1) ** 2)
        a1, a2 = (min(1.0, math.sqrt(max(x, 0.03) ** 4 + 2 * fin)) for x in (r, min(1.0, r * m["ratio2"])))
        d = (1 - m["w2"]) * D(a1) + m["w2"] * D(a2)
        s.append(math.log1p((sum(m["f0"]) / 3 * min(d, 400) + m["vernis"] * 0.04 * min(D(max(m["vernis_r"], 0.03) ** 2), 400)) / F0_ORD))
    return s


def teinte(f0):
    l = [math.log(max(x, 1e-3)) for x in f0]
    return [x - sum(l) / 3 for x in l]


NATURELLES = {"bois", "pierre", "cuir", "ceramique", "verre", "terre", "ecorce"}  # une même substance s'y reconnaît sous tous ses polis
SEUIL_PROFIL = 1.3      # écart de reflet en logarithme : un facteur 1,4 sur la rugosité. En dessous, rien ne distingue deux plastiques à huit vues
SEUIL_TEINTE = 0.2      # sous ce seuil, le reflet d'un voisin coloré suffit à changer la teinte d'un métal


def _avec_mesuree(a, b):
    """Matière mesurée (`mesurees.py`) : le nom et la famille décident. Deux noms font deux matières, sauf cuirs, pierres et bois. Face à une matière simulée, la famille
    doit différer, sauf pour les tissus."""
    x, y = (a, b) if a.get("mesuree") else (b, a)
    if y.get("mesuree"):
        return x["mesuree"] != y["mesuree"] and not (x["sur"] == y["sur"] and x["sur"] in ("cuir", "pierre", "bois"))
    return y["sur"] != x["sur"] or x["sur"] == "tissu"


def separables(a, b, pas):
    """Deux substances peuvent-elles porter deux étiquettes dans une même scène ? Non si une finition ou un état de l'une peut donner les mesures de l'autre."""
    if a.get("mesuree") or b.get("mesuree"):
        return _avec_mesuree(a, b)
    if a["metal"] and b["metal"]:  # la teinte seule. Le niveau change avec la finition : 0,98 sur les nervures de `moka_pot`, 0,38 sur son corps (E079)
        return max(abs(x - y) for x, y in zip(teinte(a["f0"]), teinte(b["f0"]))) > SEUIL_TEINTE
    if a["metal"] != b["metal"]:
        f, g = (a, b) if a["metal"] else (b, a)
        return sum(f["f0"]) / 3 > 3.5 * sum(g["f0"]) / 3
    if bool(a.get("verre")) != bool(b.get("verre")):
        return True  # on voit à travers l'un, pas à travers l'autre
    va, vb = (pente_vue(m["A"], pas)[0] if m["A"] else 0.0 for m in (a, b))
    couche = lambda m: m["vernis"] > 0.5 or m["sorte"] == "email"
    duvet = lambda m: m["sheen"] > 0.1
    if a["sur"] == b["sur"] and a["sur"] in NATURELLES and couche(a) == couche(b) and duvet(a) == duvet(b):
        return False  # bois brut et ciré, pierre brute et polie, cuir mat et lustré, grainé et lisse
    if min(va, vb) > 0.05 and a["A"][:2] == b["A"][:2]:
        return False  # même trame visible : même matière, quel que soit le poli
    if max(va, vb) > 0.07 and (min(va, vb) < 0.35 * max(va, vb) or min(va, vb) > 0.05 and a["sur"] != b["sur"]):
        return True
    if abs(a["sheen"] - b["sheen"]) > 0.35:
        return True
    return max(abs(x - y) for x, y in zip(profil(a, pas), profil(b, pas))) > SEUIL_PROFIL


ECART_PROCHE = 0.6      # loi v3 : écart de reflet qui suffit entre deux familles de matière quand la couleur change aussi, celui de l'ancien simulateur (`simulateur.distincts`)


def distinctes(a, b, pas, couleur_nette=False):
    """Loi v3 : deux substances peuvent-elles porter deux étiquettes dans une même scène ? Oui dès qu'un indice visible les distingue, même si leurs reflets sont proches.

    `separables` écartait toute paire aux reflets proches, et `habillage.placer` donnait alors la même étiquette à deux pièces de couleurs différentes : le réseau apprenait que
    « même reflet » veut toujours dire « même matière » (E100). Ici deux trames visibles différentes suffisent, ou, entre deux familles de matière (pierre et peinture, cuir et plastique), une couleur nettement différente avec un léger
    écart de reflet. Dans une même famille la couleur ne compte pas : un plastique en deux couleurs est une seule matière (P1)."""
    if separables(a, b, pas):
        return True
    if a.get("mesuree") or b.get("mesuree"):
        return False
    if a["metal"] or b["metal"] or a.get("verre") or b.get("verre"):
        return False  # deux gris, ou un métal noirci contre un plastique noir : rien ne les distingue
    couche = lambda m: m["vernis"] > 0.5 or m["sorte"] == "email"
    duvet = lambda m: m["sheen"] > 0.1
    if a["sur"] == b["sur"] and a["sur"] in NATURELLES and couche(a) == couche(b) and duvet(a) == duvet(b):
        return False
    va, vb = (pente_vue(m["A"], pas)[0] if m["A"] else 0.0 for m in (a, b))
    memes = bool(a["A"] and b["A"] and tuple(a["A"][:2]) == tuple(b["A"][:2]))
    if memes and min(va, vb) > 0.05:
        return False
    if not memes and max(va, vb) > 0.07:
        return True
    return couleur_nette and a["sur"] != b["sur"] and max(abs(x - y) for x, y in zip(profil(a, pas), profil(b, pas))) > ECART_PROCHE


def assortiment(alea, K, theme, pas, sortes=None, essais=60, regle=None):
    """`K` substances deux à deux séparables. Une fois sur trois, on en tire une proche d'une autre : même sorte, brillance ou trame différente."""
    regle = regle or separables
    poids = PAR_THEME[theme]
    s = []
    for _ in range(essais * K):
        if len(s) == K:
            break
        if sortes:
            m = substance(alea, sortes[len(s)], pas) if len(s) < len(sortes) else substance(alea, alea.choice(sortes), pas)
        elif s and alea.random() < 0.3:
            m = substance(alea, alea.choice(s)["sorte"], pas)
        else:
            m = substance(alea, alea.choices(list(poids), list(poids.values()))[0], pas)
        if all(regle(m, x, pas) for x in s):
            s.append(m)
    return s


def voisines(alea, K, theme, pas, essais=80, genre=None):
    """`genre` « eclat seul » (loi v7) : les voisines sont lisses, sans aucune trame, et portent la marque `voisine`. Loi v6 : `K` substances, dont deux ou trois du même genre que l'oeil peut confondre et que la règle sépare sûrement (`separables`). Rend (substances, genre, combien de voisines).

    Dans nos lots, deux métaux de couleurs différentes ne cohabitent que dans 0 à 10 % des scènes, et deux plastiques d'éclats différents dans 2 à 4 %. Les réseaux y disaient « même matière » (cuivre et nickel, plastique satiné et brillant)."""
    seul = genre == "eclat seul"
    genre, s = "eclats" if seul else alea.choices(("metaux", "eclats", "etoffes"), (0.4, 0.35, 0.25))[0], []
    n = min(max(K, 2), alea.choice((2, 2, 3)))
    libres = alea.sample(list(TEINTES_METAL), len(TEINTES_METAL) - 1 if alea.random() < 0.7 else len(TEINTES_METAL))
    for _ in range(essais * n):
        if len(s) == n:
            break
        if genre == "metaux":
            couleur = "gris" if not s and alea.random() < 0.7 else alea.choice(libres)  # un gris le plus souvent, comme les vrais objets
            m = substance(alea, "metal", pas, alea.choice(TEINTES_METAL[couleur]))
        else:
            m = substance(alea, alea.choice(ECLATS if genre == "eclats" else ETOFFES), pas)
            if genre == "eclats" and (seul or alea.random() < 0.6):
                m["A"] = None  # lisses toutes les deux : il ne reste que l'éclat
            if seul:
                m["voisine"] = True
        if all(separables(m, x, pas) for x in s):
            s.append(m)
    n, poids = len(s), PAR_THEME[theme]
    for _ in range(essais * K):
        if len(s) >= K:
            break
        m = substance(alea, alea.choices(list(poids), list(poids.values()))[0], pas)
        if all(separables(m, x, pas) for x in s):
            s.append(m)
    return s, genre, n


ETATS_FORTS = {"rouille", "calcaire", "salete_incrustee"}  # dépôts : dose réduite, pour ne pas couvrir la substance


def tirer_etat(alea, m, proba=0.6):
    """Un état pour cette matière, ou rien : tuile d'état, dose, masque, usure lente et arêtes polies."""
    e = {"tuile": None, "dose": 0.0, "masque": "partout", "usure": 0.0, "echelle": 30.0, "aretes": 0.0, "creux": 0.0, "derive": 0.0, "irise": 0.0}
    if alea.random() > proba:
        return e
    if alea.random() < 0.75:
        vraies, faits = _textures(m["sur"], "etat"), _reliefs(m["sur"], "etat")
        if vraies and alea.random() < 0.35:
            e["tuile"] = ("texture", alea.choice(vraies), 0)
        elif faits:
            e["tuile"] = ("relief", alea.choice(faits), alea.randrange(VARIANTES))
        if e["tuile"]:
            fort = e["tuile"][1] in ETATS_FORTS or "ouille" in Fiches.lire(e["tuile"], "famille")
            e["dose"] = alea.uniform(0.3, 0.7) if fort else alea.uniform(0.5, 1.2)
            e["dose"] = min(e["dose"], 0.4 / max(1e-3, -Fiches.lire(e["tuile"], "s_moyen")))  # une patine ne fait pas d'un acier un autre métal
            e["masque"] = alea.choices(["partout", "taches", "aretes", "creux", "dessus", "contact"], [0.35, 0.25, 0.1, 0.1, 0.1, 0.1])[0]
    if alea.random() < 0.5:
        e["usure"], e["echelle"] = alea.uniform(0.05, 0.4 if m["metal"] else 0.16), math.exp(alea.uniform(math.log(6), math.log(120)))
    if m["metal"] and alea.random() < 0.55:
        e["irise"], e["echelle"] = alea.uniform(0.02, 0.1), math.exp(alea.uniform(math.log(5), math.log(80)))
    if alea.random() < 0.3:
        e["aretes"] = alea.uniform(0.15, 0.6 if m["metal"] else 0.35)  # arêtes polies par le frottement
    if alea.random() < 0.3:
        e["creux"] = alea.uniform(0.1, 0.5)  # creux plus sombres et plus mats
    if not m["metal"] and alea.random() < 0.5:  # zone lustrée ou matie par l'usage, toujours à bord progressif
        if not e["tuile"]:
            e["masque"] = alea.choice(["contact", "dessus", "taches"])
        if e["masque"] != "partout":
            e["derive"] = alea.uniform(-0.3, 0.3)
    return e


def graine_de(*x):
    return zlib.crc32(repr(x).encode())


def verifier_scene(mats, pas, regle=None):
    """Liste des paires de matières d'une scène que la règle interdit. Vide si la scène est cohérente."""
    return [(i, j) for i in range(len(mats)) for j in range(i) if not (regle or separables)(mats[i], mats[j], pas)]


def moyenne_etat(ref):
    """Effet moyen d'une tuile d'état sur la rugosité et sur F0 : il doit rester faible, sinon l'état passerait pour une autre matière."""
    return Fiches.lire(ref, "r_moyen"), Fiches.lire(ref, "s_moyen")
