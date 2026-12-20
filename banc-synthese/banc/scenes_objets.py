"""Scènes réalistes multi-objets s11 à s14, issues de modèles 3D à slots matériaux séparés par pièce
(Objaverse 1.0 / Sketchfab CC BY 4.0 et Khronos glTF-Sample-Assets CC BY 4.0).

Contrairement à un atlas unique, chaque pièce et chaque matière a déjà son propre slot dans le GLB : l'affectation
des étiquettes est donc exacte par face, par simple dictionnaire, comme `s10_sneaker`. Les matériaux Cycles combinent
les textures d'origine (couleurs imprimées, normales) avec une usure 3D procédurale et un micro-grain propres à chaque
matière, à métallicité constante par matériau et rugosité bornée (P1, Q14, Q15).
"""

import io
import json
import struct
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

from banc import relief
from banc.commun import racine
from banc.modele import Materiau, Scene, poser
from banc.scenes_realistes import ECHANTILLONS_REALISTES

GLTF_VERS_LOCAL = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])

COULEURS_APERCU = {
    "acier_vieilli": (0.72, 0.74, 0.78),
    "metal_noir": (0.22, 0.24, 0.28),
    "bakelite": (0.55, 0.35, 0.20),
    "bois_poignee": (0.85, 0.58, 0.18),
    "verre_optique": (0.25, 0.80, 0.95),
    "acier": (0.75, 0.77, 0.82),
    "or_brosse": (0.92, 0.70, 0.18),
    "fibre_carbone": (0.35, 0.25, 0.65),
    "caoutchouc_noir": (0.15, 0.15, 0.18),
    "cadran": (0.95, 0.90, 0.65),
    "verre": (0.25, 0.80, 0.95),
    "bois_verni": (0.65, 0.18, 0.15),
    "laiton": (0.90, 0.68, 0.15),
    "plastique_brillant": (0.95, 0.35, 0.25),
    "acier_sombre": (0.25, 0.28, 0.32),
    "plastique_satine": (0.90, 0.90, 0.88),
    "plastique_mat_noir": (0.16, 0.16, 0.19),
    "plastique_brillant_noir": (0.45, 0.22, 0.62),
    "chrome": (0.78, 0.80, 0.85),
}


def lire_glb_brut(chemin):
    """En-tête JSON et tampon binaire d'un fichier GLB."""
    data = Path(chemin).read_bytes()
    magic, _, _, jlen, _ = struct.unpack("<4sIIII", data[:20])
    if magic != b"glTF":
        raise ValueError(f"{chemin} n'est pas un GLB")
    gltf = json.loads(data[20 : 20 + jlen].decode("utf-8"))
    off = 20 + jlen
    blen, _ = struct.unpack("<II", data[off : off + 8])
    return gltf, data[off + 8 : off + 8 + blen]


def extraire_textures_glb(chemin, dossier_sortie):
    """Extrait les images embarquées utiles de chaque matériau du GLB dans `dossier_sortie`.
    Renvoie `{nom_slot: {couleur, arm, normale, facteur_couleur}}`."""
    gltf, bin_buf = lire_glb_brut(chemin)
    dossier_sortie.mkdir(parents=True, exist_ok=True)
    cache_img = {}

    def sauver_image(tex_info, suffixe):
        if not tex_info:
            return None
        img_idx = gltf["textures"][tex_info["index"]]["source"]
        if img_idx in cache_img:
            return cache_img[img_idx]
        img = gltf["images"][img_idx]
        bv = gltf["bufferViews"][img["bufferView"]]
        raw = bin_buf[bv.get("byteOffset", 0) : bv.get("byteOffset", 0) + bv["byteLength"]]
        mime = img.get("mimeType", "image/png")
        ext = ".jpg" if "jpeg" in mime or "jpg" in mime else ".png"
        nom = f"tex_{img_idx:02d}_{suffixe}{ext}"
        cible = dossier_sortie / nom
        if not cible.exists():
            cible.write_bytes(raw)
        cache_img[img_idx] = cible
        return cible

    sortie = {}
    for i, mt in enumerate(gltf.get("materials", [])):
        nom = mt.get("name") or f"mat_{i}"
        p = mt.get("pbrMetallicRoughness", {})
        sortie[nom] = {
            "couleur": sauver_image(p.get("baseColorTexture"), "col"),
            "arm": sauver_image(p.get("metallicRoughnessTexture"), "arm"),
            "normale": sauver_image(mt.get("normalTexture"), "nor"),
            "facteur_couleur": tuple(float(x) for x in p.get("baseColorFactor", [1.0, 1.0, 1.0])[:3]),
        }
    return sortie


def charger_glb(chemin, nom_scene):
    """Lit les pièces du GLB dans le repère local Z-haut, avec leurs normales de sommets et textures extraites."""
    dossier_tex = racine() / "sources" / "extraits" / nom_scene
    tex_par_slot = extraire_textures_glb(chemin, dossier_tex)
    scene = trimesh.load(chemin, force="scene", process=False)
    pieces = []
    for noeud in scene.graph.nodes_geometry:
        T, nom_geo = scene.graph[noeud]
        g = scene.geometry[nom_geo]
        v = trimesh.transform_points(np.asarray(g.vertices, float), T) @ GLTF_VERS_LOCAL.T
        n_lin = np.asarray(g.vertex_normals, float) @ np.linalg.inv(T[:3, :3])
        n = relief.normer(n_lin @ GLTF_VERS_LOCAL.T)
        f = np.asarray(g.faces, np.int32)
        uv = getattr(g.visual, "uv", None)
        uv_coin = (np.asarray(uv, np.float32)[f] if uv is not None and len(uv) == len(v)
                   else np.zeros((len(f), 3, 2), np.float32))
        slot = g.visual.material.name if hasattr(g.visual, "material") and g.visual.material else "NONE"
        pieces.append(dict(noeud=noeud, slot=slot, v=v, f=f, n=n, uv_coin=uv_coin,
                           textures=tex_par_slot.get(slot, {})))
    return pieces


def couleur_moyenne_image(chemin):
    im = np.asarray(Image.open(chemin).convert("RGB"), np.float32) / 255.0
    return tuple(float(x) for x in (im ** 2.2).mean((0, 1)))


def assembler_scene(nom_scene, piege, chemin_glb, taille_cible_mm, azimut_deg, regle_piece, defs_materiaux,
                    base, haut, notes_extra=(), axe_taille="max", rotation_locale=None):
    """Assemble une scène multi-slots à partir d'un GLB : orientation locale optionnelle (pose stable sur le plateau),
    mise à l'échelle, rotation autour de Z, pose sur le plateau, variantes de matériaux Cycles et vérifications."""
    pieces = charger_glb(chemin_glb, nom_scene)
    R0 = np.eye(3) if rotation_locale is None else np.asarray(rotation_locale, float)
    tout = np.vstack([p["v"] @ R0.T for p in pieces])
    centre = (tout.min(0) + tout.max(0)) / 2.0
    etendue = tout.max(0) - tout.min(0)
    ref = float(etendue[2] if axe_taille == "z" else etendue.max())
    echelle = taille_cible_mm / ref
    angle = np.radians(azimut_deg)
    c, s = np.cos(angle), np.sin(angle)
    Rz = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    R_tot = Rz @ R0

    # Repère monde pour tourner les normales de sommets exactement comme `poser`
    from banc.modele import repere
    e1, e2 = repere(haut)
    M_monde = np.vstack([e1, e2, haut]).T  # local -> monde

    etiquettes = []
    assignations = []
    for p in pieces:
        info = regle_piece(p)
        if info is None:
            continue
        nom_mat = info["materiau"]
        if nom_mat not in etiquettes:
            etiquettes.append(nom_mat)
        assignations.append((p, info))
    etiquettes = sorted(etiquettes)

    variantes, cles, textures_copie = [], {}, {}
    sommets_l, normales_l, faces_l, mat_face_l, var_face_l, uv_l, col_face_l = [], [], [], [], [], [], []
    decal = 0
    cache_moy = {}

    for p, info in assignations:
        nom_mat = info["materiau"]
        m_id = etiquettes.index(nom_mat)
        tex_voulues = info.get("textures") or {}
        noms_tex = {}
        for k in ("couleur", "arm", "normale"):
            src = tex_voulues.get(k)
            if src is not None:
                src = Path(src)
                noms_tex[k] = src.name
                textures_copie[src.name] = str(src)
        cle = (m_id, tuple(sorted(noms_tex.items())))
        if cle not in cles:
            cles[cle] = len(variantes)
            variantes.append({"materiau": m_id, "textures": noms_tex})
        v_id = cles[cle]

        v_loc = (p["v"] @ R0.T - np.r_[centre[:2], tout[:, 2].min()]) @ Rz.T * echelle
        n_monde = relief.normer((p["n"] @ R_tot.T) @ M_monde.T)
        nf = len(p["f"])

        if "couleur" in info and info["couleur"] is not None:
            col = np.array(info["couleur"], np.float32)
        elif tex_voulues.get("couleur") is not None:
            cp = str(tex_voulues["couleur"])
            if cp not in cache_moy:
                cache_moy[cp] = couleur_moyenne_image(cp)
            col = np.array(cache_moy[cp], np.float32)
        elif defs_materiaux[nom_mat].metal > 0.5 and any(defs_materiaux[nom_mat].couleur_metal):
            col = np.array(defs_materiaux[nom_mat].couleur_metal, np.float32)
        else:
            col = np.array(p["textures"].get("facteur_couleur", (0.5, 0.5, 0.5)), np.float32)

        sommets_l.append(v_loc)
        normales_l.append(n_monde)
        faces_l.append(p["f"] + decal)
        mat_face_l.append(np.full(nf, m_id, np.int32))
        var_face_l.append(np.full(nf, v_id, np.int32))
        uv_l.append(p["uv_coin"])
        col_face_l.append(np.tile(col, (nf, 1)))
        decal += len(v_loc)

    v_local = np.vstack(sommets_l)
    monde = poser(v_local, base, haut) + 0.02 * haut
    f = np.vstack(faces_l)
    mf = np.concatenate(mat_face_l)
    vf = np.concatenate(var_face_l)
    normales = np.vstack(normales_l).astype(np.float32)
    materiaux = [defs_materiaux[e] for e in etiquettes]
    verre = any(m.verre for m in materiaux)
    aires = np.linalg.norm(np.cross(monde[f[:, 1]] - monde[f[:, 0]], monde[f[:, 2]] - monde[f[:, 0]]), axis=1) / 2.0

    notes = [
        *notes_extra,
        f"{len(f)} faces, {len(materiaux)} matériaux, taille {taille_cible_mm:g} mm ({axe_taille})",
        "étiquettes exactes par slot matériau du GLB d'origine, sans seuillage de texture ni retouche manuelle",
        "aire par matériau (mm²) : " + ", ".join(f"{e} {aires[mf == i].sum():.0f}" for i, e in enumerate(etiquettes)),
    ]
    return Scene(
        nom=nom_scene, piege=piege, sommets=monde, faces=f, materiau_face=mf,
        couleur_face=np.vstack(col_face_l).astype(np.float32), materiaux=materiaux,
        normales_sommets=normales, tier="d4", blender="5.2", verite_par_tier=True,
        echantillons=ECHANTILLONS_REALISTES, uv_coin=np.vstack(uv_l).astype(np.float32),
        variantes=variantes, variante_face=vf, textures=textures_copie,
        rebonds_transmission=8 if verre else 0, notes=notes,
    )


# ---------------------------------------------------------------------------
# s11 : 1930's Movie Camera (Objaverse 9310aa5cc17043949589a4eee7d08164, CC BY)
# ---------------------------------------------------------------------------
MATERIAUX_S11 = {
    "acier_vieilli": Materiau("acier_vieilli", metal=1.0, rugosite=0.22, plage_rugosite=(0.12, 0.34),
                              usure=0.8, micro_grain=0.04, echelle_grain=3.5, utiliser_arm=False),
    "metal_noir": Materiau("metal_noir", metal=1.0, rugosite=0.28, plage_rugosite=(0.18, 0.38),
                           usure=0.7, micro_grain=0.05, echelle_grain=3.0, utiliser_arm=False),
    "bakelite": Materiau("bakelite", metal=0.0, rugosite=0.48, plage_rugosite=(0.40, 0.56),
                         rugosite_diffuse=0.35, usure=0.65, micro_grain=0.06, echelle_grain=4.0, utiliser_arm=False),
    "bois_poignee": Materiau("bois_poignee", metal=0.0, rugosite=0.65, plage_rugosite=(0.55, 0.78),
                             rugosite_diffuse=0.5, usure=0.7, micro_grain=0.14, echelle_grain=2.5, utiliser_arm=False),
    "verre_optique": Materiau("verre_optique", metal=0.0, rugosite=0.01, ior=1.52, verre=True,
                              ombre_transparente=True, transmission_ombre=0.92, utiliser_arm=False),
}


def s11_camera_cinema(base, haut):
    chemin = racine() / "sources" / "objaverse" / "9310aa5cc17043949589a4eee7d08164.glb"

    def regle(p):
        slot = p["slot"]
        t = p["textures"]
        if slot == "Metal":
            return dict(materiau="acier_vieilli", textures={"couleur": t.get("couleur")})
        if slot == "Blackmetal":
            return dict(materiau="metal_noir", textures={"couleur": t.get("couleur")})
        if slot in ("Darkplastic", "Creamplastic"):
            return dict(materiau="bakelite", textures={"couleur": t.get("couleur")})
        if slot == "Handle":
            return dict(materiau="bois_poignee", textures={"couleur": t.get("couleur")})
        if slot == "Lense":
            return dict(materiau="verre_optique", textures={})
        raise ValueError(f"s11 slot inconnu : {slot}")

    return assembler_scene(
        "s11_camera_cinema",
        "caméra cinéma années 30 : deux métaux (acier et métal noir), bakélite en deux couleurs, poignée mate, verre optique",
        chemin, taille_cible_mm=240.0, azimut_deg=-35.0, regle_piece=regle, defs_materiaux=MATERIAUX_S11,
        base=base, haut=haut,
        notes_extra=["modèle « 1930's Movie Camera » (Objaverse 9310aa5cc17043949589a4eee7d08164, CC BY 4.0)",
                     "piège P1 : bakélite en deux couleurs (sombre et crème), piège Q14 : acier clair contre métal noir"],
    )


# ---------------------------------------------------------------------------
# s12 : ChronographWatch (Khronos glTF-Sample-Assets, CC BY 4.0)
# ---------------------------------------------------------------------------
MATERIAUX_S12 = {
    "acier": Materiau("acier", metal=1.0, couleur_metal=(0.76, 0.77, 0.80), rugosite=0.20,
                      plage_rugosite=(0.10, 0.28), usure=0.65, micro_grain=0.03, echelle_grain=5.0, utiliser_arm=True),
    "or_brosse": Materiau("or_brosse", metal=1.0, couleur_metal=(0.94, 0.69, 0.27), rugosite=0.24,
                          plage_rugosite=(0.15, 0.32), usure=0.65, micro_grain=0.04, echelle_grain=4.5,
                          utiliser_arm=False),
    "fibre_carbone": Materiau("fibre_carbone", metal=0.0, rugosite=0.26, plage_rugosite=(0.18, 0.34),
                              rugosite_diffuse=0.2, usure=0.4, force_normales=1.4, utiliser_arm=False),
    "caoutchouc_noir": Materiau("caoutchouc_noir", metal=0.0, rugosite=0.65, plage_rugosite=(0.56, 0.76),
                                rugosite_diffuse=0.55, usure=0.55, micro_grain=0.10, echelle_grain=3.5,
                                utiliser_arm=False),
    "cadran": Materiau("cadran", metal=0.0, rugosite=0.72, plage_rugosite=(0.64, 0.82),
                       rugosite_diffuse=0.55, usure=0.25, micro_grain=0.03, echelle_grain=6.0, utiliser_arm=False),
    "verre": Materiau("verre", metal=0.0, rugosite=0.01, ior=1.50, verre=True,
                      ombre_transparente=True, transmission_ombre=0.94, utiliser_arm=False),
}


def s12_montre(base, haut):
    chemin = racine() / "sources" / "khronos" / "ChronographWatch.glb"

    def regle(p):
        slot = p["slot"]
        t = p["textures"]
        if slot in ("Button Metal", "Hand Metal"):
            return dict(materiau="acier", textures={})
        if slot in ("Clasp DGG", "Backplate Khronos"):
            return dict(materiau="acier", textures={"couleur": t.get("couleur"), "arm": t.get("arm")})
        if slot in ("Bezel Frame Gold", "Hand Color Gold"):
            return dict(materiau="or_brosse", textures={})
        if slot == "Band Carbon Fiber Gold":
            return dict(materiau="fibre_carbone", couleur=(0.045, 0.045, 0.05),
                        textures={"normale": t.get("normale")})
        if slot in ("Band Plastic Gold", "Button Plastic Gold", "Hand Plastic"):
            return dict(materiau="caoutchouc_noir", couleur=(0.035, 0.035, 0.038), textures={})
        if slot == "Watch Face":
            return dict(materiau="cadran", textures={"couleur": t.get("couleur")})
        if slot == "Glass Face":
            return dict(materiau="verre", textures={})
        raise ValueError(f"s12 slot inconnu : {slot}")

    # Pose physiquement stable calculée sur l'enveloppe convexe : montre posée sur le flanc, cadran incliné de +10°
    t = np.radians(10.0)
    ct, st = np.cos(t), np.sin(t)
    R_flanc = np.array([[0.0, 0.0, -1.0], [st, ct, 0.0], [ct, -st, 0.0]])

    return assembler_scene(
        "s12_montre",
        "montre chronographe posée sur le flanc : acier contre or brossé (Q14), fibre de carbone noire contre caoutchouc noir, cadran sous verre plat",
        chemin, taille_cible_mm=155.0, azimut_deg=65.0, regle_piece=regle, defs_materiaux=MATERIAUX_S12,
        base=base, haut=haut, rotation_locale=R_flanc,
        notes_extra=["modèle « ChronographWatch » (Khronos glTF-Sample-Assets, CC BY 4.0)",
                     "posée sur le flanc en équilibre statique (enveloppe convexe, cadran incliné de +10° vers le haut)",
                     "cadran et aiguilles visibles derrière `Glass Face` : cas de référence pour `materiau_sous_verre.png`",
                     "pièges : fibre de carbone noire contre caoutchouc noir, acier contre or brossé (Q14)"],
    )


# ---------------------------------------------------------------------------
# s13 : Coffee Grinder, PBR (Objaverse 2aff2683d357453ab534dc55f3edf735, CC BY)
# ---------------------------------------------------------------------------
MATERIAUX_S13 = {
    "bois_verni": Materiau("bois_verni", metal=0.0, rugosite=0.38, plage_rugosite=(0.26, 0.50),
                           rugosite_diffuse=0.25, usure=0.55, force_normales=1.0, utiliser_arm=True),
    "laiton": Materiau("laiton", metal=1.0, rugosite=0.24, plage_rugosite=(0.14, 0.34),
                       usure=0.6, micro_grain=0.03, echelle_grain=4.5, force_normales=1.0, utiliser_arm=True),
    "plastique_brillant": Materiau("plastique_brillant", metal=0.0, rugosite=0.16, plage_rugosite=(0.10, 0.24),
                                   usure=0.45, force_normales=0.8, utiliser_arm=True),
    "acier_sombre": Materiau("acier_sombre", metal=1.0, rugosite=0.30, plage_rugosite=(0.22, 0.40),
                             usure=0.6, micro_grain=0.05, echelle_grain=3.5, force_normales=1.0, utiliser_arm=True),
}


def s13_moulin_cafe(base, haut):
    chemin = racine() / "sources" / "objaverse" / "2aff2683d357453ab534dc55f3edf735.glb"

    def regle(p):
        slot = p["slot"]
        t = p["textures"]
        noms = {"wood": "bois_verni", "brass": "laiton", "plastic": "plastique_brillant", "others": "acier_sombre"}
        if slot not in noms:
            raise ValueError(f"s13 slot inconnu : {slot}")
        return dict(materiau=noms[slot], textures={k: t.get(k) for k in ("couleur", "arm", "normale")})

    return assembler_scene(
        "s13_moulin_cafe",
        "moulin à café ancien : bois verni décoré, laiton vieilli, bouton plastique brillant rouge, mécanisme acier sombre",
        chemin, taille_cible_mm=165.0, azimut_deg=60.0, axe_taille="z", regle_piece=regle,
        defs_materiaux=MATERIAUX_S13, base=base, haut=haut,
        notes_extra=["modèle « Coffee Grinder, PBR » (Objaverse 2aff2683d357453ab534dc55f3edf735, CC BY 4.0)",
                     "4 jeux PBR séparés (couleur, rugosité, normales) enrichis par une patine légère cohérente"],
    )


# ---------------------------------------------------------------------------
# s14 : Polaroid Camera (Objaverse 920ad62faa9d4aa48bc6e9535f3d07fe, CC BY)
# ---------------------------------------------------------------------------
MATERIAUX_S14 = {
    "plastique_satine": Materiau("plastique_satine", metal=0.0, rugosite=0.32, plage_rugosite=(0.24, 0.40),
                                 rugosite_diffuse=0.25, usure=0.55, force_normales=0.6, micro_grain=0.03,
                                 echelle_grain=4.5, utiliser_arm=False),
    "plastique_mat_noir": Materiau("plastique_mat_noir", metal=0.0, rugosite=0.64, plage_rugosite=(0.55, 0.74),
                                   rugosite_diffuse=0.5, usure=0.55, force_normales=0.9, micro_grain=0.06,
                                   echelle_grain=3.5, utiliser_arm=False),
    "plastique_brillant_noir": Materiau("plastique_brillant_noir", metal=0.0, rugosite=0.14,
                                        plage_rugosite=(0.08, 0.22), usure=0.45, micro_grain=0.015,
                                        echelle_grain=6.0, utiliser_arm=False),
    "chrome": Materiau("chrome", metal=1.0, couleur_metal=(0.78, 0.79, 0.82), rugosite=0.16,
                       plage_rugosite=(0.08, 0.24), usure=0.55, micro_grain=0.025, echelle_grain=5.0,
                       utiliser_arm=False),
    "verre": Materiau("verre", metal=0.0, rugosite=0.01, ior=1.52, verre=True,
                      ombre_transparente=True, transmission_ombre=0.92, utiliser_arm=False),
}
COULEURS_POLAROID = {
    "Blanco": (0.86, 0.86, 0.84),
    "Blanco01": (0.88, 0.88, 0.86),
    "Gris": (0.14, 0.14, 0.15),
    "Rojo": (0.72, 0.03, 0.03),
    "Amarillo": (0.78, 0.48, 0.02),
    "Naranja": (0.78, 0.18, 0.02),
    "orangestripr": (0.85, 0.28, 0.02),
    "Verde": (0.03, 0.36, 0.06),
    "Azul": (0.04, 0.20, 0.72),
    "Negro": (0.035, 0.035, 0.038),
    "Negro01": (0.028, 0.028, 0.032),
}


def s14_polaroid(base, haut):
    chemin = racine() / "sources" / "objaverse" / "920ad62faa9d4aa48bc6e9535f3d07fe.glb"

    def regle(p):
        slot = p["slot"]
        t = p["textures"]
        if slot in ("Blanco", "Blanco01", "Gris", "Rojo", "Amarillo", "Naranja", "orangestripr", "Verde", "Azul"):
            return dict(materiau="plastique_satine", couleur=COULEURS_POLAROID[slot],
                        textures={"normale": t.get("normale")} if t.get("normale") else {})
        if slot == "Negro":
            return dict(materiau="plastique_mat_noir", couleur=COULEURS_POLAROID[slot],
                        textures={"normale": t.get("normale")} if t.get("normale") else {})
        if slot == "Negro01":
            return dict(materiau="plastique_brillant_noir", couleur=COULEURS_POLAROID[slot], textures={})
        if slot == "metal":
            return dict(materiau="chrome", textures={})
        if slot == "material":
            return dict(materiau="verre", textures={})
        raise ValueError(f"s14 slot inconnu : {slot}")

    return assembler_scene(
        "s14_polaroid",
        "Polaroid multi-couleurs : même plastique satiné en 8 couleurs (P1), plastique noir mat contre noir brillant, chrome, verre",
        chemin, taille_cible_mm=160.0, azimut_deg=65.0, regle_piece=regle, defs_materiaux=MATERIAUX_S14,
        base=base, haut=haut,
        notes_extra=["modèle « Polaroid Camera » (Objaverse 920ad62faa9d4aa48bc6e9535f3d07fe, CC BY 4.0)",
                     "double piège : même plastique satiné en 8 couleurs (blanc, rouge, jaune, arc-en-ciel, gris), et "
                     "deux plastiques noirs de même couleur (mat grainé contre brillant lisse)"],
    )


SCENES_OBJETS = {
    "s11_camera_cinema": s11_camera_cinema,
    "s12_montre": s12_montre,
    "s13_moulin_cafe": s13_moulin_cafe,
    "s14_polaroid": s14_polaroid,
}
