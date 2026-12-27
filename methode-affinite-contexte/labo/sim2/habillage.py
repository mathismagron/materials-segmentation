"""Matières et couleurs des modèles à vraies pièces (loi v2).

Un emplacement de matière du modèle porte une couleur et une substance. Son nom et ses réglages (métal, rugosité, verre) suggèrent la substance, sans la
fixer : une part reste au hasard, pour que le réseau ne devine pas la matière d'après l'objet. Comme sur un vrai objet assemblé, un changement de pièce avec
changement de couleur est le plus souvent un changement de matière (7 fois sur 10), une même matière existe aussi en deux couleurs (3 sur 10), et deux
matières ont parfois la même couleur. Les anciennes familles gardent des couleurs sans lien avec la matière. Les recettes fabriquent les configurations que
nous ratons sur les vrais objets.
"""

import colorsys
import math
import re

import numpy as np

from labo.sim2 import matieres as M

# Mot du nom d'un emplacement : ce qu'il suggère. Une chaîne seule est une sorte de `M.SORTES`, « metal:x » un métal précis
INDICES = [
    (r"socle", ["bois_verni", "bois_cire", "pierre_polie", "plastique_mat", "metal", "email"]),
    (r"brass|laiton", ["metal:laiton"]), (r"copper|cuivre", ["metal:cuivre"]), (r"bronze", ["metal:bronze"]), (r"gold|golden|dore", ["metal:or"]), (r"silver|argent", ["metal:argent"]),
    (r"chrome", ["metal:chrome"]), (r"alu", ["metal:aluminium"]), (r"steel|iron|inox|acier", ["metal:acier"]), (r"nickel", ["metal:nickel"]), (r"metal", ["metal"]),
    (r"rubber|tire|tyre|grip|caoutchouc", ["caoutchouc"]), (r"plastic|pvc|abs|poly", ["plastique_brillant", "plastique_satine", "plastique_mat"]),
    (r"glass|lens|crystal|window|verre", ["verre"]), (r"leather|cuir", ["cuir_lisse", "cuir_graine", "daim", "cuir_verni"]),
    (r"fabric|cloth|textile|cotton|canvas|strap|tissu", ["tissu", "tissu", "satin"]), (r"velvet|fur|wool|fleece", ["tissu_duveteux"]), (r"wood|oak|pine|bois", ["bois_brut", "bois_cire", "bois_verni"]),
    (r"ceramic|porcelain|china", ["email"]), (r"clay|terracotta", ["terre_cuite"]), (r"stone|rock|marble|concrete|pierre", ["pierre_polie", "pierre_brute"]),
    (r"paper|cardboard|label", ["papier"]), (r"paint|lacquer|varnish|laque", ["laque"]), (r"foam|sponge", ["mousse"]), (r"wax|candle", ["cire"]),
]
TEINTES = r"red|blue|green|black|white|yellow|grey|gray|orange|pink|purple|brown|dark|light|color|colour|rouge|bleu|vert|noir|blanc"
GENERIQUES = {"", "material", "mat", "lambert", "phong", "blinn", "standard", "standardsurface", "default", "defaultmaterial", "none", "materialx", "m", "aistandardsurface", "initialshadinggroup"}


def racine(nom):
    """Le nom sans chiffres ni mots de couleur : « Plastic_Red.001 » et « plastic blue » sont le même."""
    return re.sub(TEINTES, "", re.sub(r"[^a-z]", "", nom.lower()))


def indice(e):
    """(choix de sortes, chance de le suivre) d'après le nom, puis les réglages du modèle."""
    nom = e.get("nom", "").lower()
    for motif, sortes in INDICES:
        if re.search(motif, nom):
            return sortes, 0.75
    if e.get("verre"):
        return ["verre", "plastique_brillant"], 0.5
    metal, rugo = e.get("metal"), e.get("rugosite")
    if metal is not None and metal >= 0.7 and rugo is not None and (metal < 0.999 or rugo < 0.999):  # 1 et 1 : le réglage par défaut d'un export
        return ["metal"], 0.55
    if metal is not None and metal < 0.3 and rugo is not None and rugo <= 0.25:
        return ["plastique_brillant", "plastique_brillant", "laque", "email"], 0.5
    return None, 0.0


def cle(e):
    r = racine(e.get("nom", ""))
    reglage = tuple(None if e.get(k) is None else round(e[k], 1) for k in ("metal", "rugosite"))
    return ("" if r in GENERIQUES else r), reglage


def meme_couleur(palette, teinte, i, j):
    return teinte[i] == teinte[j] or float(np.abs(np.sqrt(palette[teinte[i]]) - np.sqrt(palette[teinte[j]])).max()) < 0.1


def grouper(alea, infos, aires, palette, teinte):
    """Des groupes d'emplacements qui porteront la même substance, formés du plus grand au plus petit d'après la couleur, puis le nom."""
    groupes = []
    for k in np.argsort(-aires):
        k, c = int(k), cle(infos[int(k)])[0]
        pareils = [g for g in groupes if any(meme_couleur(palette, teinte, k, j) for j in g)]
        nommes = [g for g in groupes if c and cle(infos[g[0]])[0] == c]
        if pareils and alea.random() < 0.68:  # même couleur : le plus souvent la même matière, parfois pas
            alea.choice(pareils).append(k)
        elif nommes and alea.random() < 0.4:  # « plastic_red » et « plastic_blue »
            alea.choice(nommes).append(k)
        elif groupes and not pareils and alea.random() < 0.3:
            alea.choice(groupes).append(k)
        else:
            groupes.append([k])
    return groupes


def tirer(alea, quoi, pas):
    """Une substance de cette sorte, ou de ce métal précis."""
    sorte, _, nom = quoi.partition(":")
    if nom:
        for _ in range(200):
            m = M.substance(alea, "metal", pas)
            if m["nom"] == nom:
                return m
    return M.substance(alea, sorte, pas)


def placer(alea, mats, choix, theme, pas, essais=14, nette=None):
    """Indice, dans `mats`, d'une substance suivant `choix` (ou le thème) : une nouvelle si elle se distingue des autres, sinon la plus proche déjà là.

    `nette` (loi v3) : pour chaque substance déjà là, vrai si la couleur de la nouvelle pièce diffère nettement de toutes les siennes. Des reflets proches ne suffisent alors
    plus à réunir deux pièces."""
    poids = M.PAR_THEME[theme]
    passe = lambda m, j: M.separables(m, mats[j], pas) if nette is None else M.distinctes(m, mats[j], pas, nette(j))
    for i in range(essais):
        quoi = alea.choice(choix) if choix and i < essais // 2 + 2 else alea.choices(list(poids), list(poids.values()))[0]
        m = tirer(alea, quoi, pas)
        if all(passe(m, j) for j in range(len(mats))):
            mats.append(m)
            return len(mats) - 1
        if choix and i == essais // 2:  # ce qu'on voulait est déjà là sous une forme indiscernable : c'est la même matière
            proches = [j for j, x in enumerate(mats) if x["sorte"] == m["sorte"] and not passe(m, j)]
            if proches:
                return alea.choice(proches)
    proches = [j for j in range(len(mats)) if not passe(m, j)]
    return alea.choice(proches) if proches else alea.randrange(len(mats))


def couleur_nette(alea, l, s):
    c = np.array(colorsys.hsv_to_rgb(alea.random(), alea.uniform(*s), 1.0)) + 0.02
    return np.minimum(0.92, alea.uniform(*l) * c / c.mean())


def couleurs_des_emplacements(alea, infos, couleur):
    """(palette, teinte de chaque emplacement, mode) : la couleur d'origine du modèle, ou une couleur tirée par emplacement."""
    n = len(infos)
    origine = np.array([e.get("couleur") or [1.0, 1.0, 1.0] for e in infos])
    if len(np.unique(np.sqrt(origine).round(1), axis=0)) >= 2 and alea.random() < 0.6:
        g = alea.uniform(0.85, 1.2)
        return np.clip(origine**g * alea.uniform(0.8, 1.1), 0.012, 0.88), np.arange(n), "emplacement"
    if alea.random() < 0.08:
        return np.array([couleur(alea)]), np.zeros(n, int), "unique"
    palette, teinte = [], np.zeros(n, int)
    for k in range(n):
        if k and alea.random() < 0.25:
            teinte[k] = teinte[alea.randrange(k)]
        else:
            teinte[k] = len(palette)
            palette.append(couleur(alea))
    return np.array(palette), teinte, "libre"


def habiller(alea, infos, aires, theme, pas, recette, couleur, proches=False):
    """(substances, substance de chaque emplacement, palette, teinte de chaque emplacement, mode des couleurs).

    `recette` : None pour le cas général, ou le nom d'une configuration difficile. `couleur` : le tirage de couleur de l'usine. `proches` : loi v3, `M.distinctes`."""
    n = len(infos)
    ordre = [int(k) for k in np.argsort(-aires)]
    mats, affecte = [], np.zeros(n, int)

    def metal(nom):
        mats.append(tirer(alea, "metal:" + nom if nom else "metal", pas))
        return len(mats) - 1

    if recette == "poignee" and n >= 2:
        # Grand corps métallique, poignée ou bouton en plastique noir mat
        corps = metal(alea.choice(["aluminium", "aluminium", "acier", "chrome", None]))
        noir = placer(alea, mats, ["plastique_mat"], "usage", pas)
        petits = ordre[1:]
        poignee = set(alea.sample(petits, max(1, min(len(petits), alea.choice([1, 1, 2, len(petits) // 2])))))
        for k in range(n):
            affecte[k] = noir if k in poignee else corps if k == ordre[0] or alea.random() < 0.8 else placer(alea, mats, None, "metal", pas)
        palette = np.array([couleur(alea), couleur_nette(alea, (0.012, 0.045), (0.0, 0.2))])
        return mats, affecte, palette, np.where(np.arange(n)[:, None] == np.array(sorted(poignee))[None], 1, 0).max(1), "recette"
    if recette == "laiton" and n >= 2:
        # Petite pièce de laiton sur de l'aluminium
        corps, laiton = metal("aluminium"), metal(alea.choice(["laiton", "laiton", "laiton_pale"]))
        petits = set(ordre[-max(1, (n - 1) // alea.choice([1, 2, 3])) :]) - {ordre[0]}
        for k in range(n):
            affecte[k] = laiton if k in petits else corps
        if n - len(petits) > 1 and alea.random() < 0.5:
            affecte[ordre[1]] = placer(alea, mats, ["plastique_mat"], "usage", pas)
        return mats, affecte, np.array([couleur(alea)]), np.zeros(n, int), "recette"
    if recette == "bronze_peint":
        # Statue de bronze peinte par endroits : des emplacements entiers ici, des plages dans l'usine
        bronze = metal(alea.choice(["bronze", "bronze", "cuivre", "laiton"]))
        peinture = placer(alea, mats, ["laque", "plastique_mat"], "tout", pas)
        for k in ordre[1:]:
            affecte[k] = peinture if alea.random() < 0.35 else bronze
        affecte[ordre[0]] = bronze
        t = np.where(affecte == peinture, 1 + np.arange(n) % 3, 0)
        return mats, affecte, np.array([couleur(alea) for _ in range(4)]), t, "recette"
    if recette == "plastiques" and n >= 2:
        # Coque brillante contre poignée mate, de la même couleur
        a, b = placer(alea, mats, ["plastique_brillant"], "jouet", pas), placer(alea, mats, ["plastique_mat"], "jouet", pas)
        for i, k in enumerate(ordre):
            affecte[k] = a if i == 0 else b if i == 1 else alea.choice([a, b])
        return mats, affecte, np.array([couleur(alea)]), np.zeros(n, int), "recette"
    if recette == "blancs" and n >= 2:
        # Tissu, cuir et caoutchouc, tous blancs
        sortes = alea.sample([["tissu"], ["cuir_lisse", "cuir_graine"], ["caoutchouc"]], min(n, alea.choice([2, 3, 3])))
        idx = [placer(alea, mats, s, "textile", pas) for s in sortes]
        for i, k in enumerate(ordre):
            affecte[k] = idx[i] if i < len(idx) else alea.choice(idx)
        return mats, affecte, np.array([couleur_nette(alea, (0.55, 0.85), (0.0, 0.07)) for _ in range(3)]), np.array([alea.randrange(3) for _ in range(n)]), "recette"

    palette, teinte, mode = couleurs_des_emplacements(alea, infos, couleur)
    groupes = grouper(alea, infos, aires, palette, teinte)
    if alea.random() < 0.08:  # un vrai objet n'a parfois qu'une matière
        groupes = [[k for g in groupes for k in g]]
    poses = set()
    while len(groupes) > 12:  # au-delà de douze substances, les plus petites prennent celle d'un autre groupe
        g = groupes.pop()
        groupes[alea.randrange(len(groupes))] += g
    for g in groupes:
        choix, p = indice(infos[g[0]])
        nette = (lambda j: not any(meme_couleur(palette, teinte, a, b) for a in g for b in range(n) if b in poses and affecte[b] == j)) if proches else None
        k = placer(alea, mats, choix if choix and alea.random() < p else None, theme, pas, nette=nette)
        poses.update(g)
        affecte[g] = k
    return mats, affecte, palette, teinte, mode


def statuette(alea, n_slots, pas, couleur):
    """Une statuette sur son socle (le dernier emplacement). Rend (substances, substance de chaque emplacement, palette, teinte, métal à découvrir ou rien).

    Le plus souvent un métal sous une couche non métallique (patine, peinture), à nu sur les arêtes : deux matières. Parfois le métal nu, parfois la couche
    seule. Le socle est en pierre polie, en bois ou en plastique."""
    mats = [tirer(alea, "metal:" + alea.choice(["bronze", "bronze", "laiton", "cuivre", "etain"]), pas)]
    etat = alea.choices(["use", "couvert", "nu"], [0.7, 0.15, 0.15])[0]
    def poser_(sortes):  # une substance de ces sortes-là seulement, distincte de celles déjà posées
        for _ in range(40):
            m = tirer(alea, alea.choice(sortes), pas)
            if all(M.separables(m, x, pas) for x in mats):
                mats.append(m)
                return len(mats) - 1
        return 0

    couche = 0 if etat == "nu" else poser_(["laque", "plastique_mat", "plastique_satine", "email"])  # jamais le métal qu'elle couvre
    pied = poser_(["pierre_polie", "pierre_polie", "bois_verni", "bois_cire", "plastique_satine", "plastique_brillant"])  # une autre matière que la statuette
    if not pied:
        pied = placer(alea, mats, ["pierre_brute"], "pierre", pas)
    affecte = np.full(n_slots, couche)
    affecte[-1] = pied
    # patine verte ou brune, peinture de toute couleur ; le socle le plus souvent d'une autre couleur
    teinte_de = lambda t, l, s: np.clip(np.array(colorsys.hsv_to_rgb(alea.uniform(*t), alea.uniform(*s), 1.0)) * alea.uniform(*l), 0.012, 0.85)
    patine = teinte_de((0.25, 0.48), (0.04, 0.3), (0.2, 0.7)) if alea.random() < 0.4 else teinte_de((0.04, 0.12), (0.03, 0.2), (0.3, 0.8)) if alea.random() < 0.3 else couleur(alea)
    socle_ = patine * alea.uniform(0.9, 1.1) if alea.random() < 0.2 else couleur(alea)
    teinte = np.zeros(n_slots, int)
    teinte[-1] = 1
    return mats, affecte, np.array([patine, socle_]), teinte, 0 if etat == "use" and couche else None
