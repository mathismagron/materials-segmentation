"""Matières et couleurs des modèles à vraies pièces (loi v2).

Un emplacement de matière du modèle porte une substance. Son nom et ses réglages (métal, rugosité, verre) la suggèrent, sans la fixer : une part reste au
hasard, pour que le réseau ne devine pas la matière d'après l'objet. Deux emplacements qui ne diffèrent que par la couleur portent souvent la même
substance, et la vérité ne les sépare pas. Les recettes fabriquent les configurations que nous ratons sur les vrais objets.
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


def grouper(alea, infos, aires):
    """Des groupes d'emplacements qui porteront la même substance, du plus grand au plus petit."""
    groupes, cles = [], []
    for k in np.argsort(-aires):
        k, c = int(k), cle(infos[k])
        p = 0.75 if c[0] else 0.45 if c[1] != (None, None) else 0.2
        deja = [i for i, x in enumerate(cles) if x == c]
        if deja and alea.random() < p:
            groupes[alea.choice(deja)].append(k)
        else:
            groupes.append([k]), cles.append(c)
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


def placer(alea, mats, choix, theme, pas, essais=14):
    """Indice, dans `mats`, d'une substance suivant `choix` (ou le thème) : une nouvelle si elle se distingue des autres, sinon la plus proche déjà là."""
    poids = M.PAR_THEME[theme]
    for i in range(essais):
        quoi = alea.choice(choix) if choix and i < essais // 2 + 2 else alea.choices(list(poids), list(poids.values()))[0]
        m = tirer(alea, quoi, pas)
        if all(M.separables(m, x, pas) for x in mats):
            mats.append(m)
            return len(mats) - 1
        if choix and i == essais // 2:  # ce qu'on voulait est déjà là sous une forme indiscernable : c'est la même matière
            proches = [j for j, x in enumerate(mats) if x["sorte"] == m["sorte"] and not M.separables(m, x, pas)]
            if proches:
                return alea.choice(proches)
    proches = [j for j, x in enumerate(mats) if not M.separables(m, x, pas)]
    return alea.choice(proches) if proches else alea.randrange(len(mats))


def couleur_nette(alea, l, s):
    c = np.array(colorsys.hsv_to_rgb(alea.random(), alea.uniform(*s), 1.0)) + 0.02
    return np.minimum(0.92, alea.uniform(*l) * c / c.mean())


def _couleurs(alea, infos, affecte, couleur):
    """(palette, teinte de chaque emplacement, mode)."""
    n = len(infos)
    mode = alea.choices(["emplacement", "libre", "unique", "liee"], [0.35, 0.4, 0.15, 0.1])[0]
    origine = np.array([e.get("couleur") or [1.0, 1.0, 1.0] for e in infos])
    if mode == "emplacement" and (len(np.unique(origine.round(2), axis=0)) < 2 and origine.mean() > 0.6):
        mode = "libre"  # un modèle sans couleurs : tout blanc
    if mode == "emplacement":
        g = alea.uniform(0.85, 1.2)
        return np.clip(origine**g * alea.uniform(0.8, 1.1), 0.012, 0.88), np.arange(n), mode
    if mode == "libre":
        palette = [couleur(alea) for _ in range(n)]
        t = np.array([alea.randrange(n) if alea.random() < 0.25 else k for k in range(n)])
        return np.array(palette), t, mode
    if mode == "unique":
        return np.array([couleur(alea)]), np.zeros(n, int), mode
    return np.array([couleur(alea) for _ in range(int(affecte.max()) + 1)]), affecte.copy(), mode


def habiller(alea, infos, aires, theme, pas, recette, couleur):
    """(substances, substance de chaque emplacement, palette, teinte de chaque emplacement, mode des couleurs).

    `recette` : None pour le cas général, ou le nom d'une configuration difficile. `couleur` : le tirage de couleur de l'usine."""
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

    groupes = grouper(alea, infos, aires)
    if alea.random() < 0.1:  # un vrai objet n'a parfois qu'une matière
        groupes = [[k for g in groupes for k in g]]
    while len(groupes) > 12:  # au-delà de douze substances, les plus petites prennent celle d'un autre groupe
        g = groupes.pop()
        groupes[alea.randrange(len(groupes))] += g
    for g in groupes:
        choix, p = indice(infos[g[0]])
        k = placer(alea, mats, choix if choix and alea.random() < p else None, theme, pas)
        affecte[g] = k
    palette, teinte, mode = _couleurs(alea, infos, affecte, couleur)
    return mats, affecte, palette, teinte, mode
