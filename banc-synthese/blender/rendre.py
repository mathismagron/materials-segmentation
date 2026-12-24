"""Rendu d'une scène du banc dans Blender (Cycles, processeur ou GPU) : 4.2.8 pour les scènes paramétriques en d8,
5.2.6 pour les scènes réalistes. La version attendue est `blender` dans `scene.json` (4.2 si absente) : un autre
Blender refuse de rendre.

Lancer : blender -b --factory-startup --python-exit-code 1 -P blender/rendre.py -- <dossier verite> [options]
Lit `scene.json` et `geometrie.npz`, écrit `brut/pose_KK/led_LL.exr` (30 LED), `toutes.exr` et `verite.exr`.
Une pose déjà rendue (fichier `fait`) est sautée.
"""

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

AOV = [("albedo", "COLOR"), ("rugosite", "VALUE"), ("metal", "VALUE"), ("objet", "VALUE")]
OPENCV_VERS_BLENDER = np.diag([1.0, -1.0, -1.0])
BLENDER_5 = bpy.app.version >= (5, 0, 0)


def verifier_version(desc):
    attendu = tuple(int(x) for x in desc.get("blender", "4.2").split("."))
    if tuple(bpy.app.version[:2]) != attendu:
        raise RuntimeError(f"scène prévue pour Blender {desc.get('blender', '4.2')}, lancée avec {bpy.app.version_string}")


def arguments():
    ap = argparse.ArgumentParser()
    ap.add_argument("verite")
    ap.add_argument("--poses", type=int, nargs="*")
    ap.add_argument("--echantillons", type=int)
    ap.add_argument("--graine", type=int, help="remplace la graine de la scène, pour mesurer le bruit")
    ap.add_argument("--sortie", help="dossier brut, par défaut <verite>/brut")
    ap.add_argument("--gpu", action="store_true")
    ap.add_argument("--fils", type=int, default=0)
    ap.add_argument("--sans-plateau", action="store_true")
    ap.add_argument("--caustiques", type=int, choices=[0, 1], help="remplace le réglage de la scène")
    ap.add_argument("--ecretage-indirect", type=float, help="sample clamp indirect de Cycles, 0 sans écrêtage")
    ap.add_argument("--flou-brillant", type=float, help="filter glossy de Cycles, remplace le réglage de la scène")
    ap.add_argument("--blend", action="store_true", help="enregistre aussi scene.blend dans le dossier brut")
    return ap.parse_args(sys.argv[sys.argv.index("--") + 1:])


def vider():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
        for d in list(coll):
            coll.remove(d)


def regler_cycles(scene, desc, args):
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.device = "GPU" if args.gpu else "CPU"
    if args.gpu:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for t in ("OPTIX", "CUDA", "HIP"):
            try:
                prefs.compute_device_type = t
                prefs.get_devices()
                if any(d.type == t for d in prefs.devices):
                    break
            except TypeError:
                continue
        gpus = [d for d in prefs.devices if d.type == prefs.compute_device_type]
        if not gpus:
            raise RuntimeError("aucun GPU vu par Cycles")
        for d in prefs.devices:
            d.use = d in gpus
        print(f"GPU {prefs.compute_device_type} : {', '.join(d.name for d in gpus)}", flush=True)
    c.samples = args.echantillons or desc["echantillons"]
    seuil_adapt = float(desc.get("adaptatif_seuil", 0.0))
    c.use_adaptive_sampling = seuil_adapt > 0.0
    if c.use_adaptive_sampling:
        c.adaptive_threshold = seuil_adapt
        c.adaptive_min_samples = min(c.samples, int(desc.get("adaptatif_min", 0)))
    c.use_denoising = False
    c.sample_clamp_direct = 0.0
    c.sample_clamp_indirect = (args.ecretage_indirect if args.ecretage_indirect is not None
                               else desc.get("ecretage_indirect", 0.0))
    c.blur_glossy = args.flou_brillant if args.flou_brillant is not None else desc.get("flou_brillant", 0.0)
    c.max_bounces = 8
    c.diffuse_bounces = 4
    c.glossy_bounces = 4
    c.transmission_bounces = desc.get("rebonds_transmission", 0)
    if c.transmission_bounces:
        c.max_bounces = max(c.max_bounces, 4 + c.transmission_bounces)
    c.volume_bounces = 0
    c.transparent_max_bounces = 8
    c.caustics_reflective = bool(args.caustiques if args.caustiques is not None else desc.get("caustiques", 1))
    c.caustics_refractive = False
    c.pixel_filter_type = "BOX"
    c.filter_width = 1.0
    c.use_light_tree = not desc.get("par_led", False)
    scene.render.threads_mode = "FIXED" if args.fils else "AUTO"
    if args.fils:
        scene.render.threads = args.fils
    scene.render.use_persistent_data = bool(desc.get("par_led", False))
    scene.render.film_transparent = True
    scene.world = None
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x = desc["camera"]["largeur"]
    scene.render.resolution_y = desc["camera"]["hauteur"]
    scene.render.resolution_percentage = 100
    scene.render.use_border = True
    scene.render.use_crop_to_border = False
    scene.frame_set(1)


def noeud_principled(nt, m, attribut):
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.distribution = "GGX"
    p.inputs["Metallic"].default_value = m["metal"]
    p.inputs["IOR"].default_value = m["ior"]
    p.inputs["Specular IOR Level"].default_value = m["niveau_speculaire"]
    for nom in ("Coat Weight", "Sheen Weight", "Transmission Weight", "Subsurface Weight", "Emission Strength"):
        p.inputs[nom].default_value = 0.0
    if "Diffuse Roughness" in p.inputs:
        p.inputs["Diffuse Roughness"].default_value = 0.0
    p.inputs["Roughness"].default_value = m["rugosite"]
    if m.get("rugosite_variable"):
        attribut_rugosite = nt.nodes.new("ShaderNodeAttribute")
        attribut_rugosite.attribute_type = "GEOMETRY"
        attribut_rugosite.attribute_name = "rugosite"
        nt.links.new(attribut_rugosite.outputs["Fac"], p.inputs["Roughness"])
    reglages_couches(p, m)
    if m["metal"] > 0:
        p.inputs["Base Color"].default_value = (*m["couleur_metal"], 1.0)
        couleur = p.inputs["Base Color"]
    else:
        nt.links.new(attribut.outputs["Color"], p.inputs["Base Color"])
        couleur = None
    return p, couleur


def reglages_couches(p, m):
    """Couches propres aux scènes réalistes : rugosité diffuse (Oren-Nayar, Blender 4.3 et plus), Sheen des tissus,
    diffusion sous la surface. Toutes nulles par défaut, comme dans les scènes paramétriques."""
    if m.get("rugosite_diffuse", 0.0):
        if "Diffuse Roughness" not in p.inputs:
            raise RuntimeError("rugosité diffuse demandée : Blender 4.3 ou plus")
        p.inputs["Diffuse Roughness"].default_value = m["rugosite_diffuse"]
    if m.get("sheen", 0.0):
        p.inputs["Sheen Weight"].default_value = m["sheen"]
        p.inputs["Sheen Roughness"].default_value = m.get("sheen_rugosite", 0.5)
        p.inputs["Sheen Tint"].default_value = (*m.get("sheen_teinte", (1.0, 1.0, 1.0)), 1.0)
    if m.get("sss", 0.0):
        p.subsurface_method = "RANDOM_WALK"
        p.inputs["Subsurface Weight"].default_value = m["sss"]
        p.inputs["Subsurface Radius"].default_value = tuple(m.get("sss_rayon_mm", (1.0, 1.0, 1.0)))
        p.inputs["Subsurface Scale"].default_value = m.get("sss_echelle", 1.0)


def image(dossier, nom, couleur):
    im = bpy.data.images.load(str(dossier / nom), check_existing=True)
    im.colorspace_settings.name = "sRGB" if couleur else "Non-Color"
    return im


def materiau_texture(m, indice, textures, dossier):
    """Matériau réaliste des scènes multi-objets (s11 à s14) : couleur (texture d'origine, couleur de métal, ou
    attribut par face `albedo`), rugosité variable bornée dans `plage_rugosite` (carte ARM et/ou usure 3D procédurale :
    traces de manipulation, micro-rayures, lustrage d'arêtes), patine légère dans les creux (AO locale courte portée),
    normales (carte d'origine et/ou micro-grain 3D). Métallicité strictement constante par matériau. Un verre transmet,
    et laisse passer les rayons d'ombre si `ombre_transparente`."""
    mat = bpy.data.materials.new(f"{m['nom']}_{indice}")
    mat.use_nodes = True
    mat.pass_index = indice
    nt = mat.node_tree
    nt.nodes.clear()
    sortie = nt.nodes.new("ShaderNodeOutputMaterial")
    sortie.target = "CYCLES"
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.distribution = "GGX"
    p.inputs["IOR"].default_value = m["ior"]
    p.inputs["Specular IOR Level"].default_value = m["niveau_speculaire"]
    for nom in ("Coat Weight", "Sheen Weight", "Transmission Weight", "Subsurface Weight", "Emission Strength"):
        p.inputs[nom].default_value = 0.0
    p.inputs["Metallic"].default_value = m["metal"]
    reglages_couches(p, m)

    usure = float(m.get("usure", 0.0))
    micro_grain = float(m.get("micro_grain", 0.0))
    coord = nt.nodes.new("ShaderNodeTexCoord") if (usure > 0 or micro_grain > 0) else None
    geom = nt.nodes.new("ShaderNodeNewGeometry") if usure > 0 else None

    # 1. Couleur de base (albédo pour diélectrique, F0 pour métal)
    couleur = None
    if m.get("verre"):
        p.inputs["Base Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    elif textures.get("couleur"):
        tc = nt.nodes.new("ShaderNodeTexImage")
        tc.image = image(dossier, textures["couleur"], True)
        couleur = tc.outputs["Color"]
    elif m["metal"] > 0.5 and any(m.get("couleur_metal", (0, 0, 0))):
        c_met = m["couleur_metal"]
        rgb = nt.nodes.new("ShaderNodeRGB")
        rgb.outputs[0].default_value = (*c_met, 1.0)
        couleur = rgb.outputs[0]
    else:
        attr = nt.nodes.new("ShaderNodeAttribute")
        attr.attribute_type = "GEOMETRY"
        attr.attribute_name = "albedo"
        couleur = attr.outputs["Color"]

    # Patine légère en coordonnées 3D objet (mm) + fine poussière dans les creux (courbure Pointiness, sans rayon
    # secondaire, donc 100 % sûr pour les passes AOV et la somme des LED)
    if couleur is not None and usure > 0 and not m.get("verre"):
        bruit_pat = nt.nodes.new("ShaderNodeTexNoise")
        bruit_pat.inputs["Scale"].default_value = 0.045
        bruit_pat.inputs["Detail"].default_value = 6.0
        bruit_pat.inputs["Roughness"].default_value = 0.55
        nt.links.new(coord.outputs["Object"], bruit_pat.inputs["Vector"])

        amp = 0.06 * usure if m["metal"] > 0.5 else 0.08 * usure
        map_pat = nt.nodes.new("ShaderNodeMapRange")
        map_pat.inputs["From Min"].default_value = 0.25
        map_pat.inputs["From Max"].default_value = 0.75
        map_pat.inputs["To Min"].default_value = 1.0 - amp
        map_pat.inputs["To Max"].default_value = 1.0 + amp
        nt.links.new(bruit_pat.outputs["Fac"], map_pat.inputs["Value"])

        map_creux = nt.nodes.new("ShaderNodeMapRange")
        map_creux.inputs["From Min"].default_value = 0.42
        map_creux.inputs["From Max"].default_value = 0.50
        map_creux.inputs["To Min"].default_value = 1.0 - 0.16 * usure
        map_creux.inputs["To Max"].default_value = 1.0
        nt.links.new(geom.outputs["Pointiness"], map_creux.inputs["Value"])

        mul_fac = nt.nodes.new("ShaderNodeMath")
        mul_fac.operation = "MULTIPLY"
        nt.links.new(map_pat.outputs["Result"], mul_fac.inputs[0])
        nt.links.new(map_creux.outputs["Result"], mul_fac.inputs[1])

        gris = nt.nodes.new("ShaderNodeCombineColor")
        for canal in ("Red", "Green", "Blue"):
            nt.links.new(mul_fac.outputs[0], gris.inputs[canal])

        mix_col = nt.nodes.new("ShaderNodeMix")
        mix_col.data_type = "RGBA"
        mix_col.blend_type = "MULTIPLY"
        mix_col.inputs["Factor"].default_value = 1.0
        nt.links.new(couleur, mix_col.inputs[6])
        nt.links.new(gris.outputs["Color"], mix_col.inputs[7])
        couleur = mix_col.outputs[2]

    if couleur is not None:
        nt.links.new(couleur, p.inputs["Base Color"])

    # 2. Rugosité variable (Q15) strictement bornée dans plage_rugosite
    plage = m.get("plage_rugosite") or ()
    r_min, r_max = (float(plage[0]), float(plage[1])) if len(plage) == 2 else (None, None)
    rugosite = None
    if textures.get("arm") and m.get("utiliser_arm", True):
        ta = nt.nodes.new("ShaderNodeTexImage")
        ta.image = image(dossier, textures["arm"], False)
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(ta.outputs["Color"], sep.inputs["Color"])
        if r_min is not None:
            mr = nt.nodes.new("ShaderNodeMapRange")
            mr.inputs["From Min"].default_value = 0.05
            mr.inputs["From Max"].default_value = 0.95
            mr.inputs["To Min"].default_value = r_min
            mr.inputs["To Max"].default_value = r_max
            nt.links.new(sep.outputs["Green"], mr.inputs["Value"])
            rugosite = mr.outputs["Result"]
        else:
            ajout = nt.nodes.new("ShaderNodeMath")
            ajout.operation = "ADD"
            ajout.use_clamp = True
            ajout.inputs[1].default_value = m.get("decalage_rugosite", 0.0)
            nt.links.new(sep.outputs["Green"], ajout.inputs[0])
            rugosite = ajout.outputs[0]

    if usure > 0 and r_min is not None:
        # Traces de doigts / frottement large échelle + micro-rayures fines + léger lustrage aux arêtes
        bruit_gros = nt.nodes.new("ShaderNodeTexNoise")
        bruit_gros.inputs["Scale"].default_value = 0.035
        bruit_gros.inputs["Detail"].default_value = 6.0
        bruit_gros.inputs["Roughness"].default_value = 0.6
        nt.links.new(coord.outputs["Object"], bruit_gros.inputs["Vector"])

        bruit_fin = nt.nodes.new("ShaderNodeTexNoise")
        bruit_fin.inputs["Scale"].default_value = 0.85
        bruit_fin.inputs["Detail"].default_value = 8.0
        bruit_fin.inputs["Roughness"].default_value = 0.65
        nt.links.new(coord.outputs["Object"], bruit_fin.inputs["Vector"])

        mel_bruit = nt.nodes.new("ShaderNodeMix")
        mel_bruit.data_type = "FLOAT"
        mel_bruit.inputs["Factor"].default_value = 0.35
        nt.links.new(bruit_gros.outputs["Fac"], mel_bruit.inputs[2])
        nt.links.new(bruit_fin.outputs["Fac"], mel_bruit.inputs[3])

        # Arêtes saillantes légèrement plus lustrées par le frottement (Pointiness > 0.52 -> rugosité plus basse)
        map_ar = nt.nodes.new("ShaderNodeMapRange")
        map_ar.inputs["From Min"].default_value = 0.48
        map_ar.inputs["From Max"].default_value = 0.58
        map_ar.inputs["To Min"].default_value = 0.06 * usure
        map_ar.inputs["To Max"].default_value = -0.18 * usure
        nt.links.new(geom.outputs["Pointiness"], map_ar.inputs["Value"])

        somme_u = nt.nodes.new("ShaderNodeMath")
        somme_u.operation = "ADD"
        somme_u.use_clamp = True
        nt.links.new(mel_bruit.outputs[0], somme_u.inputs[0])
        nt.links.new(map_ar.outputs["Result"], somme_u.inputs[1])

        map_r = nt.nodes.new("ShaderNodeMapRange")
        map_r.inputs["From Min"].default_value = 0.25
        map_r.inputs["From Max"].default_value = 0.75
        map_r.inputs["To Min"].default_value = r_min
        map_r.inputs["To Max"].default_value = r_max
        nt.links.new(somme_u.outputs[0], map_r.inputs["Value"])

        if rugosite is not None:
            mel_r = nt.nodes.new("ShaderNodeMix")
            mel_r.data_type = "FLOAT"
            mel_r.inputs["Factor"].default_value = 0.35
            nt.links.new(rugosite, mel_r.inputs[2])
            nt.links.new(map_r.outputs["Result"], mel_r.inputs[3])
            rugosite = mel_r.outputs[0]
        else:
            rugosite = map_r.outputs["Result"]

    if rugosite is not None:
        nt.links.new(rugosite, p.inputs["Roughness"])
    else:
        p.inputs["Roughness"].default_value = 0.01 if m.get("verre") else m["rugosite"]

    # 3. Normales (carte d'origine et/ou micro-grain 3D procédural)
    normale_socket = None
    if textures.get("normale"):
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = image(dossier, textures["normale"], False)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = m.get("force_normales", 1.0)
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        normale_socket = nm.outputs["Normal"]
    if micro_grain > 0 and not m.get("verre"):
        bruit_g = nt.nodes.new("ShaderNodeTexNoise")
        bruit_g.inputs["Scale"].default_value = float(m.get("echelle_grain", 2.0))
        bruit_g.inputs["Detail"].default_value = 6.0
        bruit_g.inputs["Roughness"].default_value = 0.6
        nt.links.new(coord.outputs["Object"], bruit_g.inputs["Vector"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = micro_grain
        bump.inputs["Distance"].default_value = 0.12
        nt.links.new(bruit_g.outputs["Fac"], bump.inputs["Height"])
        if normale_socket is not None:
            nt.links.new(normale_socket, bump.inputs["Normal"])
        normale_socket = bump.outputs["Normal"]
    if normale_socket is not None:
        nt.links.new(normale_socket, p.inputs["Normal"])

    # 4. Verre (transmission + ombre transparente pour les vitres fines)
    surface = p.outputs[0]
    if m.get("verre"):
        p.inputs["Transmission Weight"].default_value = 1.0
        if m.get("ombre_transparente"):
            chemin = nt.nodes.new("ShaderNodeLightPath")
            transparent = nt.nodes.new("ShaderNodeBsdfTransparent")
            t = m.get("transmission_ombre", 0.92)
            transparent.inputs["Color"].default_value = (t, t, t, 1.0)
            melange = nt.nodes.new("ShaderNodeMixShader")
            nt.links.new(chemin.outputs["Is Shadow Ray"], melange.inputs["Fac"])
            nt.links.new(p.outputs[0], melange.inputs[1])
            nt.links.new(transparent.outputs[0], melange.inputs[2])
            surface = melange.outputs[0]
    nt.links.new(surface, sortie.inputs["Surface"])

    # 5. AOV exactement alignés sur le BSDF évalué
    for nom, genre in AOV:
        aov = nt.nodes.new("ShaderNodeOutputAOV")
        aov.aov_name = nom
        if nom == "albedo":
            if couleur is not None:
                nt.links.new(couleur, aov.inputs["Color"])
            else:
                aov.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        elif nom == "rugosite":
            if rugosite is not None:
                nt.links.new(rugosite, aov.inputs["Value"])
            else:
                aov.inputs["Value"].default_value = p.inputs["Roughness"].default_value
        elif nom == "metal":
            aov.inputs["Value"].default_value = m["metal"]
        else:
            aov.inputs["Value"].default_value = 1.0
    return mat


def materiau(m, indice, objet=True):
    mat = bpy.data.materials.new(m["nom"])
    mat.use_nodes = True
    mat.pass_index = indice
    nt = mat.node_tree
    nt.nodes.clear()
    sortie = nt.nodes.new("ShaderNodeOutputMaterial")
    sortie.target = "CYCLES"
    attribut = nt.nodes.new("ShaderNodeAttribute")
    attribut.attribute_type = "GEOMETRY"
    attribut.attribute_name = "albedo"
    if m["modele"] == "lambert":
        bsdf = nt.nodes.new("ShaderNodeBsdfDiffuse")
        bsdf.inputs["Roughness"].default_value = 0.0
        if "couleur" in m:
            bsdf.inputs["Color"].default_value = (*m["couleur"], 1.0)
            source_couleur = None
        else:
            nt.links.new(attribut.outputs["Color"], bsdf.inputs["Color"])
            source_couleur = attribut.outputs["Color"]
        rugosite, metal = 1.0, 0.0
    else:
        bsdf, entree = noeud_principled(nt, m, attribut)
        source_couleur = None if entree is not None else attribut.outputs["Color"]
        rugosite, metal = m["rugosite"], m["metal"]
    nt.links.new(bsdf.outputs[0], sortie.inputs["Surface"])
    for nom, genre in AOV:
        aov = nt.nodes.new("ShaderNodeOutputAOV")
        aov.aov_name = nom
        if nom == "albedo":
            if source_couleur is not None:
                nt.links.new(source_couleur, aov.inputs["Color"])
            elif m["modele"] == "lambert":
                aov.inputs["Color"].default_value = (*m["couleur"], 1.0)
            else:
                aov.inputs["Color"].default_value = (*m["couleur_metal"], 1.0)
        elif nom == "rugosite":
            if m.get("rugosite_variable"):
                nt.links.new(bsdf.inputs["Roughness"].links[0].from_socket, aov.inputs["Value"])
            else:
                aov.inputs["Value"].default_value = rugosite
        elif nom == "metal":
            aov.inputs["Value"].default_value = metal
        else:
            aov.inputs["Value"].default_value = 1.0 if objet else 0.0
    return mat


def objet_scene(verite, desc):
    g = np.load(verite / "geometrie.npz")
    v, f = g["sommets"], g["faces"]
    me = bpy.data.meshes.new("objet")
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", v.astype(np.float32).ravel())
    me.loops.add(f.size)
    me.loops.foreach_set("vertex_index", f.astype(np.int32).ravel())
    me.polygons.add(len(f))
    me.polygons.foreach_set("loop_start", np.arange(0, f.size, 3, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(f), 3, np.int32))
    me.update()
    me.validate()
    assert len(me.polygons) == len(f) and len(me.vertices) == len(v)
    variantes = desc.get("variantes") or []
    index = g["variante_face"] if variantes else g["materiau_face"]
    me.polygons.foreach_set("material_index", index.astype(np.int32))
    if "uv_coin" in g:
        uv = me.uv_layers.new(name="UVMap")
        uv.data.foreach_set("uv", g["uv_coin"].astype(np.float32).ravel())
    lisse = bool(g["lisse"])
    me.polygons.foreach_set("use_smooth", np.full(len(f), lisse))
    if lisse and len(g["normales_sommets"]):
        me.normals_split_custom_set_from_vertices(g["normales_sommets"].tolist())
    if "couleur_face" in g and g["couleur_face"].size:
        couleur = me.color_attributes.new("albedo", "FLOAT_COLOR", "FACE")
        rgba = np.concatenate([g["couleur_face"].reshape(-1, 3), np.ones((len(f), 1), np.float32)], 1)
    else:
        couleur = me.color_attributes.new("albedo", "FLOAT_COLOR", "CORNER")
        rgba = np.concatenate([g["couleur_coin"].reshape(-1, 3), np.ones((f.size, 1), np.float32)], 1)
    couleur.data.foreach_set("color", rgba.astype(np.float32).ravel())
    if "rugosite_coin" in g and g["rugosite_coin"].size:
        rug = me.attributes.new("rugosite", "FLOAT", "CORNER")
        rug.data.foreach_set("value", g["rugosite_coin"].astype(np.float32).ravel())
    ob = bpy.data.objects.new("objet", me)
    bpy.context.scene.collection.objects.link(ob)
    if variantes:
        for var in variantes:
            m = desc["materiaux"][var["materiau"]]
            me.materials.append(materiau_texture(m, var["materiau"] + 1, var["textures"], verite / "textures"))
    else:
        for i, m in enumerate(desc["materiaux"]):
            me.materials.append(materiau(m, i + 1))
    return ob


def plateau(desc):
    p = desc["plateau"]
    n = 128
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    haut = np.array(p["axe"])
    e1 = np.cross(haut, [1.0, 0.0, 0.0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(haut, e1)
    bord = np.array(p["centre"]) + p["rayon"] * (np.cos(t)[:, None] * e1 + np.sin(t)[:, None] * e2)
    sommets = np.vstack([p["centre"], bord])
    faces = [(0, 1 + i, 1 + (i + 1) % n) for i in range(n)]
    if np.dot(np.cross(sommets[faces[0][1]] - sommets[0], sommets[faces[0][2]] - sommets[0]), haut) < 0:
        faces = [(a, c, b) for a, b, c in faces]
    me = bpy.data.meshes.new("plateau")
    me.from_pydata(sommets.tolist(), [], faces)
    me.update()
    ob = bpy.data.objects.new("plateau", me)
    bpy.context.scene.collection.objects.link(ob)
    me.materials.append(materiau({"nom": "plateau", "modele": "lambert", "couleur": p["albedo"]}, 0, objet=False))
    return ob


def camera(desc):
    c = desc["camera"]
    cam = bpy.data.cameras.new("camera")
    cam.sensor_fit = "HORIZONTAL"
    cam.sensor_width = c["capteur_mm"]
    cam.lens = c["focale_mm"]
    cam.shift_x = c["shift_x"]
    cam.shift_y = c["shift_y"]
    cam.clip_start = 50.0
    cam.clip_end = 5000.0
    ob = bpy.data.objects.new("camera", cam)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.scene.camera = ob
    return ob


def leds(desc):
    L = desc["leds"]
    objets, axes = [], []
    for j in range(len(L["puissance"])):
        lum = bpy.data.lights.new(f"led{j:02d}", "POINT")
        lum.energy = L["puissance"][j]
        lum.color = L["couleur"]
        lum.shadow_soft_size = L["rayon"]
        lum.use_soft_falloff = False
        lum.use_nodes = True
        nt = lum.node_tree
        nt.nodes.clear()
        sortie = nt.nodes.new("ShaderNodeOutputLight")
        emission = nt.nodes.new("ShaderNodeEmission")
        coord = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(coord.outputs["Normal"], sep.inputs[0])
        moins = nt.nodes.new("ShaderNodeMath")
        moins.operation = "MULTIPLY"
        moins.inputs[1].default_value = -1.0
        nt.links.new(sep.outputs["Z"], moins.inputs[0])
        pos = nt.nodes.new("ShaderNodeMath")
        pos.operation = "MAXIMUM"
        pos.inputs[1].default_value = 0.0
        nt.links.new(moins.outputs[0], pos.inputs[0])
        puis = nt.nodes.new("ShaderNodeMath")
        puis.operation = "POWER"
        puis.inputs[1].default_value = L["mu"][j]
        nt.links.new(pos.outputs[0], puis.inputs[0])
        nt.links.new(puis.outputs[0], emission.inputs["Strength"])
        emission.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(emission.outputs[0], sortie.inputs["Surface"])
        ob = bpy.data.objects.new(f"led{j:02d}", lum)
        ob.visible_camera = False
        bpy.context.scene.collection.objects.link(ob)
        ob.lightgroup = f"led{j:02d}"
        objets.append(ob)
    return objets


def couche(scene, n_leds, par_led=False):
    vl = scene.view_layers[0]
    vl.use_pass_combined = True
    vl.use_pass_z = True
    vl.use_pass_normal = True
    vl.use_pass_material_index = True
    for nom, genre in AOV:
        a = vl.aovs.add()
        a.name, a.type = nom, genre
    if not par_led:
        for j in range(n_leds):
            vl.lightgroups.add(name=f"led{j:02d}")
    return vl


PASSES_VERITE = [("materiau", "IndexMA"), ("normale", "Normal"), ("profondeur", "Depth")] + [(n, n) for n, _ in AOV]


def compositeur_5(scene, n_leds):
    """Blender 5 : groupe de nœuds du compositeur, sorties nommées par élément, EXR multicouche écrit en plusieurs
    parties (une par passe, lues par `banc.commun.lire_exr`). Les fichiers n'ont pas de numéro d'image."""
    nt = bpy.data.node_groups.new("compositeur", "CompositorNodeTree")
    scene.compositing_node_group = nt
    scene.render.use_compositing = True
    rl = nt.nodes.new("CompositorNodeRLayers")
    noms_5 = {"IndexMA": "Material Index", "Normal": "Normal", "Depth": "Depth"}
    images = nt.nodes.new("CompositorNodeOutputFile")
    images.format.media_type = "IMAGE"
    images.format.file_format = "OPEN_EXR"
    images.format.color_depth = "16"
    images.format.color_mode = "RGB"
    images.format.exr_codec = "ZIP"
    images.file_output_items.clear()
    for nom, sortie in [(f"led_{j:02d}", f"Combined_led{j:02d}") for j in range(n_leds)] + [("toutes", "Image")]:
        images.file_output_items.new("RGBA", nom)
        nt.links.new(rl.outputs[sortie], images.inputs[nom])
    images.file_name = ""
    verite = nt.nodes.new("CompositorNodeOutputFile")
    verite.format.media_type = "MULTI_LAYER_IMAGE"
    verite.format.file_format = "OPEN_EXR_MULTILAYER"
    verite.format.color_depth = "32"
    verite.format.exr_codec = "ZIP"
    verite.file_output_items.clear()
    genres = dict(AOV)
    for nom, sortie in PASSES_VERITE:
        genre = {"Normal": "VECTOR", "albedo": "RGBA"}.get(sortie, "FLOAT" if genres.get(nom, "VALUE") == "VALUE"
                                                                else "RGBA")
        verite.file_output_items.new(genre, nom)
        nt.links.new(rl.outputs[noms_5.get(sortie, sortie)], verite.inputs[nom])
    verite.file_name = "verite"
    return images, verite


def chemins_sorties(images, verite, dossier):
    if BLENDER_5:
        images.directory = str(dossier) + os.sep
        verite.directory = str(dossier) + os.sep
    else:
        images.base_path = str(dossier) + os.sep
        verite.base_path = str(dossier / "verite_")


def compositeur_par_led(scene):
    """Mode 1 LED à la fois : un seul nœud de sortie pour la passe Combined (renommé `led_JJ` à chaque LED) et la
    sortie `verite` mutée après la LED 0."""
    if BLENDER_5:
        nt = bpy.data.node_groups.new("compositeur", "CompositorNodeTree")
        scene.compositing_node_group = nt
        scene.render.use_compositing = True
        rl = nt.nodes.new("CompositorNodeRLayers")
        noms_5 = {"IndexMA": "Material Index", "Normal": "Normal", "Depth": "Depth"}
        images = nt.nodes.new("CompositorNodeOutputFile")
        images.format.media_type = "IMAGE"
        images.format.file_format = "OPEN_EXR"
        images.format.color_depth = "16"
        images.format.color_mode = "RGB"
        images.format.exr_codec = "ZIP"
        images.file_output_items.clear()
        images.file_output_items.new("RGBA", "led_00")
        nt.links.new(rl.outputs["Image"], images.inputs[0])
        images.file_name = ""
        verite = nt.nodes.new("CompositorNodeOutputFile")
        verite.format.media_type = "MULTI_LAYER_IMAGE"
        verite.format.file_format = "OPEN_EXR_MULTILAYER"
        verite.format.color_depth = "32"
        verite.format.exr_codec = "ZIP"
        verite.file_output_items.clear()
        genres = dict(AOV)
        for nom, sortie in PASSES_VERITE:
            genre = {"Normal": "VECTOR", "albedo": "RGBA"}.get(sortie, "FLOAT" if genres.get(nom, "VALUE") == "VALUE"
                                                                    else "RGBA")
            verite.file_output_items.new(genre, nom)
            nt.links.new(rl.outputs[noms_5.get(sortie, sortie)], verite.inputs[nom])
        verite.file_name = "verite"
        return images, verite
    scene.use_nodes = True
    scene.render.use_compositing = True
    nt = scene.node_tree
    nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers")
    images = nt.nodes.new("CompositorNodeOutputFile")
    images.format.file_format = "OPEN_EXR"
    images.format.color_depth = "16"
    images.format.color_mode = "RGB"
    images.format.exr_codec = "ZIP"
    images.file_slots.clear()
    images.file_slots.new("led_00_")
    nt.links.new(rl.outputs["Image"], images.inputs[0])
    verite = nt.nodes.new("CompositorNodeOutputFile")
    verite.format.file_format = "OPEN_EXR_MULTILAYER"
    verite.format.color_depth = "32"
    verite.format.exr_codec = "ZIP"
    verite.file_slots.clear()
    for i, (nom, sortie) in enumerate(PASSES_VERITE):
        verite.layer_slots.new(nom)
        nt.links.new(rl.outputs[sortie], verite.inputs[i])
    return images, verite


def ecrire_somme_exr(scene, dossier, n_leds):
    """Écrit `toutes.exr` comme la somme exacte des 30 EXR rendus séparément, au format EXR 16 bits ZIP linéaire."""
    somme = None
    taille = None
    for j in range(n_leds):
        im = bpy.data.images.load(str(dossier / f"led_{j:02d}.exr"), check_existing=False)
        w, h = im.size
        buf = np.empty(w * h * 4, dtype=np.float32)
        im.pixels.foreach_get(buf)
        bpy.data.images.remove(im)
        if somme is None:
            somme = buf
            taille = (w, h)
        else:
            somme += buf
    somme[3::4] = 1.0
    out = bpy.data.images.new("toutes_tmp", width=taille[0], height=taille[1], alpha=False, float_buffer=True)
    out.colorspace_settings.name = "Linear Rec.709"
    out.pixels.foreach_set(somme)
    s = scene.render.image_settings
    if BLENDER_5:
        s.media_type = "IMAGE"
    s.file_format = "OPEN_EXR"
    s.color_depth = "16"
    s.color_mode = "RGB"
    s.exr_codec = "ZIP"
    out.save_render(str(dossier / "toutes.exr"), scene=scene)
    bpy.data.images.remove(out)


def compositeur(scene, n_leds, par_led=False):
    if par_led:
        return compositeur_par_led(scene)
    if BLENDER_5:
        return compositeur_5(scene, n_leds)
    scene.use_nodes = True
    scene.render.use_compositing = True
    nt = scene.node_tree
    nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers")
    images = nt.nodes.new("CompositorNodeOutputFile")
    images.format.file_format = "OPEN_EXR"
    images.format.color_depth = "16"
    images.format.color_mode = "RGB"
    images.format.exr_codec = "ZIP"
    images.file_slots.clear()
    for j in range(n_leds):
        images.file_slots.new(f"led_{j:02d}_")
        nt.links.new(rl.outputs[f"Combined_led{j:02d}"], images.inputs[j])
    images.file_slots.new("toutes_")
    nt.links.new(rl.outputs["Image"], images.inputs[n_leds])
    verite = nt.nodes.new("CompositorNodeOutputFile")
    verite.format.file_format = "OPEN_EXR_MULTILAYER"
    verite.format.color_depth = "32"
    verite.format.exr_codec = "ZIP"
    verite.file_slots.clear()
    for i, (nom, sortie) in enumerate(PASSES_VERITE):
        verite.layer_slots.new(nom)
        nt.links.new(rl.outputs[sortie], verite.inputs[i])
    return images, verite


def placer(desc, k, cam, objets_leds):
    pose = desc["poses"][k]
    R, C = np.array(pose["R"]), np.array(pose["C"])
    M = np.eye(4)
    M[:3, :3] = R @ OPENCV_VERS_BLENDER
    M[:3, 3] = C
    cam.matrix_world = Matrix(M.tolist())
    L = desc["leds"]
    for j, ob in enumerate(objets_leds):
        position = C + R @ np.array(L["position_cam"][j])
        axe = R @ np.array(L["axe_cam"][j])
        z = -axe / np.linalg.norm(axe)
        x = np.cross([0.0, 0.0, 1.0] if abs(z[2]) < 0.9 else [1.0, 0.0, 0.0], z)
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        T = np.eye(4)
        T[:3, :3] = np.stack([x, y, z], 1)
        T[:3, 3] = position
        ob.matrix_world = Matrix(T.tolist())


def cadre(scene, desc, k):
    c = desc["cadres"][k]
    W, H = desc["camera"]["largeur"], desc["camera"]["hauteur"]
    scene.render.border_min_x = c["x0"] / W
    scene.render.border_max_x = c["x1"] / W
    scene.render.border_min_y = 1 - c["y1"] / H
    scene.render.border_max_y = 1 - c["y0"] / H


def principal():
    args = arguments()
    verite = Path(args.verite).resolve()
    desc = json.loads((verite / "scene.json").read_text(encoding="utf-8"))
    verifier_version(desc)
    brut = Path(args.sortie).resolve() if args.sortie else verite / "brut"
    scene = bpy.context.scene
    vider()
    regler_cycles(scene, desc, args)
    objet_scene(verite, desc)
    if not args.sans_plateau:
        plateau(desc)
    cam = camera(desc)
    objets_leds = leds(desc)
    n = len(objets_leds)
    par_led = bool(desc.get("par_led", False))
    couche(scene, n, par_led=par_led)
    images, verite_noeud = compositeur(scene, n, par_led=par_led)
    poses = args.poses if args.poses else list(range(len(desc["poses"])))
    graine = desc["graine"] if args.graine is None else args.graine
    moities = desc.get("moities", 0)
    total = scene.cycles.samples
    passes = [("", 0)] if not moities else [("", 0), ("b", 500)]
    if moities:
        scene.cycles.samples = total // 2
        if scene.cycles.use_adaptive_sampling and scene.cycles.adaptive_min_samples:
            scene.cycles.adaptive_min_samples = min(
                scene.cycles.samples, max(16, scene.cycles.adaptive_min_samples // 2)
            )
    for k in poses:
        placer(desc, k, cam, objets_leds)
        cadre(scene, desc, k)
        for sous, decalage in passes:
            dossier = brut / f"pose_{k:02d}" / sous
            if (dossier / "fait").exists():
                continue
            dossier.mkdir(parents=True, exist_ok=True)
            chemins_sorties(images, verite_noeud, dossier)
            debut = time.time()
            if par_led:
                for j in range(n):
                    for i, ob in enumerate(objets_leds):
                        ob.hide_render = (i != j)
                    verite_noeud.mute = (j > 0)
                    if BLENDER_5:
                        images.file_output_items[0].name = f"led_{j:02d}"
                    else:
                        images.file_slots[0].path = f"led_{j:02d}_"
                    scene.cycles.seed = graine * 1000 + k * 37 + j + decalage
                    bpy.ops.render.render(write_still=False)
                for ob in objets_leds:
                    ob.hide_render = False
                for f in dossier.glob("*_0001.exr"):
                    f.replace(dossier / (f.name[: -len("_0001.exr")] + ".exr"))
                ecrire_somme_exr(scene, dossier, n)
            else:
                scene.cycles.seed = graine * 1000 + k + decalage
                bpy.ops.render.render(write_still=False)
                for f in dossier.glob("*_0001.exr"):
                    f.replace(dossier / (f.name[: -len("_0001.exr")] + ".exr"))
            duree = time.time() - debut
            attendus = [dossier / f"led_{j:02d}.exr" for j in range(n)] + [dossier / "toutes.exr", dossier / "verite.exr"]
            manquants = [p.name for p in attendus if not p.exists()]
            if manquants:
                raise RuntimeError(f"pose {k:02d} : fichiers manquants {manquants}")
            (dossier / "fait").write_text(json.dumps({"duree_s": duree, "echantillons": scene.cycles.samples,
                                                      "par_led": par_led,
                                                      "graine": graine * 1000 + k + decalage,
                                                      "appareil": scene.cycles.device,
                                                      "blender": bpy.app.version_string}), encoding="utf-8")
            print(f"pose {k:02d}{' ' + sous if sous else ''} : {duree:.1f} s", flush=True)
    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(brut / "scene.blend"))


if __name__ == "__main__":
    principal()
