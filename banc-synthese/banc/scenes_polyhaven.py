"""Scènes réalistes s11 à s14, à partir de modèles Poly Haven (CC0) : appareil photo, réveil, bombes de peinture,
projecteur. Étiquettes par face tirées des objets et des textures (`banc.modeles_polyhaven`), puis nettoyées.
"""

import numpy as np

from banc import modeles_polyhaven as mp

COULEURS_APERCU = {
    "chrome": (0.75, 0.75, 0.80), "laiton": (0.85, 0.65, 0.15), "peinture_noire": (0.15, 0.15, 0.15),
    "gainage": (0.45, 0.25, 0.55), "cuir": (0.55, 0.30, 0.15), "verre_optique": (0.30, 0.80, 0.95),
    "verre": (0.30, 0.80, 0.95), "aiguilles": (0.90, 0.10, 0.10), "laque_verte": (0.20, 0.70, 0.40),
    "cadran": (0.95, 0.90, 0.70), "laque_noire": (0.05, 0.05, 0.05), "fer_blanc": (0.70, 0.70, 0.75),
    "metal_laque": (0.20, 0.30, 0.90), "plastique_bouchon": (0.95, 0.50, 0.10), "metal_sombre": (0.35, 0.35, 0.30),
    "plastique_olive": (0.45, 0.50, 0.20), "caoutchouc": (0.60, 0.10, 0.50),
}


def luminance(col):
    return col.mean(1)


SEUIL_GAINAGE = 0.03


def etiquettes_s11(piece, ech, centres, contexte=None, normales=None):
    """Gainage : zones non métalliques du boîtier où la carte de normales a un grain fin (écart local au-dessus de
    0,03), nettement séparées de la peinture lisse sur la carte. L'objectif n'a pas de gainage : ses bagues moletées
    sont de la peinture noire sur métal."""
    metal, rug, col = ech[2]
    n = len(metal)
    grain = ech.get("energie", np.zeros(n))
    if piece["slot"] == "Camera_01_lens":
        return np.full(n, "verre_optique", dtype=object)
    lab = np.empty(n, dtype=object)
    est_metal = metal > 0.5
    dore = col[:, 0] / np.maximum(col[:, 2], 1e-3) > 3
    if piece["slot"] == "Camera_01_strap":
        lab[:] = "cuir"
        lab[est_metal] = "chrome"
        return lab
    lab[est_metal & dore] = "laiton"
    lab[est_metal & ~dore] = "chrome"
    lab[~est_metal] = "peinture_noire"
    if piece["slot"] == "Camera_01_body":
        lab[~est_metal & (grain > SEUIL_GAINAGE)] = "gainage"
    return lab


def contexte_s12(pieces):
    """Centre et rayon de la vitre, dans le plan (x, z) du cadran (le réveil regarde vers -y)."""
    vitre = next(p for p in pieces if p["slot"] == "alarm_clock_01_Glass")["v"]
    centre = vitre[:, [0, 2]].mean(0)
    return {"centre": centre, "rayon": float(np.percentile(np.linalg.norm(vitre[:, [0, 2]] - centre, axis=1), 99))}


def etiquettes_s12(piece, ech, centres, contexte=None, normales=None):
    """Le cadran est pris par la géométrie (disque face à -y sous la vitre), chiffres et graduations compris : ce sont
    des impressions, donc de la couleur."""
    metal, rug, col = ech[2]
    n = len(metal)
    if piece["slot"] == "alarm_clock_01_Glass":
        return np.full(n, "verre", dtype=object)
    if piece["noeud"] in ("second_hand", "minute_hand", "houd_hand"):
        return np.full(n, "aiguilles", dtype=object)
    lab = np.empty(n, dtype=object)
    est_metal = metal > 0.5
    vert = col[:, 1] > 1.3 * col[:, 0]
    clair = (luminance(col) > 0.3) | (luminance(ech[12][2]) > 0.25)
    lab[est_metal] = "chrome"
    lab[~est_metal & vert] = "laque_verte"
    lab[~est_metal & ~vert & clair] = "cadran"
    lab[~est_metal & ~vert & ~clair] = "laque_noire"
    if contexte is not None and normales is not None:
        dans = np.linalg.norm(centres[:, [0, 2]] - contexte["centre"], axis=1) < 0.97 * contexte["rayon"]
        face = -normales[:, 1] > 0.9
        lab[~est_metal & dans & face] = "cadran"
    return lab


HAUTEUR_BOUCHON_MM = 168.0


def etiquettes_s13(piece, ech, centres, contexte=None, normales=None):
    """Bombe : fer blanc nu (bords, fond), corps laqué et imprimé (un seul matériau, plusieurs couleurs), bouchon en
    plastique de la couleur de la bombe, au-dessus de l'épaulement (168 mm du fond, relevé sur le profil des rayons)."""
    metal, rug, col = ech[2]
    lab = np.empty(len(metal), dtype=object)
    est_metal = metal > 0.5
    z = centres[:, 2] - piece["v"][:, 2].min()
    lab[est_metal] = "fer_blanc"
    lab[~est_metal] = "metal_laque"
    lab[~est_metal & (z > HAUTEUR_BOUCHON_MM)] = "plastique_bouchon"
    return lab


def etiquettes_s14(piece, ech, centres, contexte=None, normales=None):
    metal, rug, col = ech[2]
    col_large = ech[12][2]
    n = len(metal)
    if piece["slot"] == "portable_searchlight_glass":
        return np.full(n, "verre", dtype=object)
    lab = np.empty(n, dtype=object)
    est_metal = metal > 0.5
    clair = luminance(col) > 0.4
    neutre = col_large[:, 0] / np.maximum(col_large[:, 2], 1e-3) < 1.8
    noir = luminance(col_large) < 0.05
    lab[est_metal & clair] = "chrome"
    lab[est_metal & ~clair] = "metal_sombre"
    lab[~est_metal & noir & neutre] = "caoutchouc"
    lab[~est_metal & ~(noir & neutre)] = "plastique_olive"
    return lab


CONTEXTES = {"alarm_clock_01": contexte_s12}
NETTOYAGE_PAIRES = {"Camera_01": ({"gainage", "peinture_noire"}, 60.0)}
REGLES = {"Camera_01": etiquettes_s11, "alarm_clock_01": etiquettes_s12, "spray_paint_bottles": etiquettes_s13,
          "portable_searchlight": etiquettes_s14}


def etiqueter(nom, arete=0.3, aire_min=9.0):
    """Pièces subdivisées et étiquetées. Renvoie une liste de dictionnaires (v, f, n, uv, étiquette par face, métal,
    rugosité et couleur échantillonnés) et un rapport du nettoyage."""
    pieces = mp.charger(nom)
    textures = mp.Textures(nom)
    contexte = CONTEXTES[nom](pieces) if nom in CONTEXTES else None
    sortie, rapport = [], []
    for p in pieces:
        v, f, n, uv = mp.subdiviser_piece(p, arete)
        ech = {sigma: mp.echantillonner(textures, p, uv, sigma) for sigma in (0, 2, 12)}
        if p["textures"].get("normale"):
            ech["energie"] = textures.energie_normales(p["textures"]["normale"], uv.mean(1))
        metal, rug, col = ech[0]
        nf = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        nf /= np.maximum(np.linalg.norm(nf, axis=1, keepdims=True), 1e-12)
        lab = REGLES[nom](p, ech, v[f].mean(1), contexte, nf)
        noms = sorted(set(lab))
        indices = np.array([noms.index(x) for x in lab])
        propre, change = mp.nettoyer(v, f, indices, aire_min)
        if nom in NETTOYAGE_PAIRES:
            paire, aire_paire = NETTOYAGE_PAIRES[nom]
            ids = {noms.index(x) for x in paire if x in noms}
            if len(ids) == 2:
                propre, change2 = mp.nettoyer(v, f, propre, aire_paire, fusionnables=ids)
                change += change2
        sortie.append(dict(piece=p, v=v, f=f, n=n, uv=uv, etiquette=np.array(noms, dtype=object)[propre],
                           metal=metal, rugosite=rug, couleur=col))
        rapport.append((p["noeud"], p["slot"], len(f), change))
    return sortie, rapport


def apercu_npz(nom, chemin, arete=0.6, aire_min=9.0, sans=("verre",)):
    """Écrit un npz (sommets, faces, couleur d'aperçu de l'étiquette) pour vérifier un découpage à l'œil. Les pièces
    étiquetées `sans` (le verre qui cache le cadran) sont omises."""
    morceaux, rapport = etiqueter(nom, arete, aire_min)
    morceaux = [m for m in morceaux if not set(m["etiquette"]) <= set(sans)]
    decal = np.cumsum([0] + [len(m["v"]) for m in morceaux[:-1]])
    v = np.vstack([m["v"] for m in morceaux])
    f = np.vstack([m["f"] + d for m, d in zip(morceaux, decal)])
    lab = np.concatenate([m["etiquette"] for m in morceaux])
    c = np.array([COULEURS_APERCU[x] for x in lab])
    np.savez(chemin, v=v, f=f, c=c)
    aires = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2
    bilan = {x: round(float(aires[lab == x].sum())) for x in sorted(set(lab))}
    return bilan, rapport


MATERIAUX_PH = {
    "chrome": dict(metal=1.0),
    "laiton": dict(metal=1.0),
    "metal_sombre": dict(metal=1.0),
    "fer_blanc": dict(metal=1.0),
    "peinture_noire": dict(rugosite_diffuse=0.2),
    "gainage": dict(rugosite_diffuse=0.5),
    "cuir": dict(rugosite_diffuse=0.4),
    "laque_verte": dict(rugosite_diffuse=0.2),
    "laque_noire": dict(rugosite_diffuse=0.2),
    "aiguilles": dict(rugosite_diffuse=0.2),
    "cadran": dict(rugosite_diffuse=0.6),
    "metal_laque": dict(rugosite_diffuse=0.2),
    "plastique_bouchon": dict(decalage_rugosite=0.2, rugosite_diffuse=0.3),
    "plastique_olive": dict(rugosite_diffuse=0.4),
    "caoutchouc": dict(decalage_rugosite=0.25, rugosite_diffuse=0.6),
    "verre": dict(verre=True, ombre_transparente=True),
    "verre_optique": dict(verre=True, ior=1.52),
}
SCENES_PH = {"s11_appareil_photo": "Camera_01", "s12_reveil": "alarm_clock_01", "s13_bombes": "spray_paint_bottles",
             "s14_projecteur": "portable_searchlight"}
ARETE_PH = 0.3
AZIMUT_FACE = 0.0


def construire(nom_scene, base, haut, arete=ARETE_PH):
    """Scène complète : étiquettes, une variante de matériau Blender par (étiquette, jeu de textures), modèle posé sur
    le plateau, sa face avant tournée vers l'azimut de la pose 40 (axe e1 du repère local)."""
    from banc.modele import Materiau, Scene, poser
    from banc.scenes_realistes import ECHANTILLONS_REALISTES
    modele = SCENES_PH[nom_scene]
    morceaux, rapport = etiqueter(modele, arete)
    etiquettes = sorted({x for m in morceaux for x in m["etiquette"]})
    dossier = mp.dossier_modele(modele)
    variantes, cles, textures = [], {}, {}
    faces, var_face, mat_face, uv, couleurs, sommets = [], [], [], [], [], []
    decal = 0
    for m in morceaux:
        jeu = m["piece"]["textures"]
        noms = {k: jeu[k].split("/")[-1] for k in ("couleur", "arm", "normale") if jeu.get(k)}
        for k, n in noms.items():
            textures[n] = dossier / jeu[k]
        idx = np.array([etiquettes.index(x) for x in m["etiquette"]])
        vf = np.empty(len(idx), int)
        for e in np.unique(idx):
            cle = (int(e), tuple(sorted(noms.items())))
            if cle not in cles:
                cles[cle] = len(variantes)
                variantes.append({"materiau": int(e), "textures": noms})
            vf[idx == e] = cles[cle]
        faces.append(m["f"] + decal)
        decal += len(m["v"])
        sommets.append(m["v"])
        var_face.append(vf)
        mat_face.append(idx)
        uv.append(m["uv"])
        couleurs.append(m["couleur"])
    v = np.vstack(sommets)
    centre = (v.min(0) + v.max(0)) / 2
    angle = AZIMUT_FACE + np.pi / 2
    c, s = np.cos(angle), np.sin(angle)
    R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
    monde = poser((v - np.r_[centre[:2], 0]) @ R.T, base, haut) + 0.02 * haut
    f = np.vstack(faces)
    materiaux = [Materiau(e, **{"rugosite": 0.5, **MATERIAUX_PH[e]}) for e in etiquettes]
    verre = any(MATERIAUX_PH[e].get("verre") for e in etiquettes)
    aires = np.linalg.norm(np.cross(monde[f[:, 1]] - monde[f[:, 0]], monde[f[:, 2]] - monde[f[:, 0]]), axis=1) / 2
    mf = np.concatenate(mat_face)
    notes = [f"modèle Poly Haven « {modele} » (CC0, https://polyhaven.com/a/{modele}), glTF 4k, en mm, posé sur le "
             "plateau, face avant vers l'azimut de la pose 40",
             f"maillage subdivisé (Phong) à environ {arete:g} mm, {len(f)} faces",
             "étiquettes par face tirées des objets et des textures (carte de métal, couleur, grain des normales), îles "
             "de moins de 9 mm² fondues dans leur voisine",
             "rendu : couleur, rugosité (décalée par matériau) et normales des textures, métallicité constante par "
             "matériau. Verre fin transparent pour les ombres, verre d'objectif réfractant",
             "aire par matériau (mm²) : " + ", ".join(f"{e} {aires[mf == i].sum():.0f}" for i, e in enumerate(etiquettes))]
    notes += [f"{noeud} ({slot}) : {nf} faces, {ch} faces changées au nettoyage" for noeud, slot, nf, ch in rapport]
    return Scene(nom=nom_scene, piege=f"objet réel multi-matières ({modele})", sommets=monde, faces=f,
                 materiau_face=mf, couleur_face=np.vstack(couleurs).astype(np.float32), materiaux=materiaux,
                 normales_sommets=np.zeros((0, 3)), tier="d4", blender="5.2", verite_par_tier=True,
                 echantillons=ECHANTILLONS_REALISTES, uv_coin=np.vstack(uv).astype(np.float32), variantes=variantes,
                 variante_face=np.concatenate(var_face), textures={k: str(p) for k, p in textures.items()},
                 rebonds_transmission=8 if verre else 0, notes=notes)


def fabrique(nom_scene):
    def scene(base, haut):
        return construire(nom_scene, base, haut)
    scene.__name__ = nom_scene
    return scene


SCENES_POLYHAVEN = {n: fabrique(n) for n in SCENES_PH}
