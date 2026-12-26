"""Rend des scènes de `fabriquer.py` dans Blender 5.2 (Cycles) : une image par LED et par pose, en un seul rendu par pose.

blender -b --factory-startup --python-exit-code 1 -P labo/trace/rendre.py -- <dossier> [--part i/n] [--echantillons 1024] [--gpu] [--attendre]
Écrit `<scene>/pose_K.exr` (multicouche, demi-flottants) puis `<scene>/rendu`. Une scène déjà rendue est sautée. `--attendre` : guette de
nouvelles scènes jusqu'à ce qu'un fichier `<dossier>/fini` apparaisse.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix


def arguments():
    p = argparse.ArgumentParser()
    p.add_argument("dossier", type=lambda x: Path(x).resolve())
    p.add_argument("--part", default="0/1")
    p.add_argument("--echantillons", type=int, default=1024)
    p.add_argument("--poses", type=int, default=99)
    p.add_argument("--gpu", action="store_true")
    p.add_argument("--attendre", action="store_true")
    p.add_argument("--graine", type=int, default=0, help="décale la graine de Cycles : une seconde version mesure le bruit du rendu")
    p.add_argument("--prefixe", default="pose", help="nom des images écrites")
    return p.parse_args(sys.argv[sys.argv.index("--") + 1:])


def cycles(args):
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    c = s.cycles
    c.device = "GPU" if args.gpu else "CPU"
    if args.gpu:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "OPTIX"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == "OPTIX"
        assert any(d.use for d in prefs.devices), "aucun GPU OptiX"
    c.samples = args.echantillons
    c.use_adaptive_sampling = c.use_denoising = False
    c.sample_clamp_direct, c.sample_clamp_indirect, c.blur_glossy = 0.0, 10.0, 0.3
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces, c.volume_bounces = 6, 3, 4, 0, 0
    c.caustics_reflective, c.caustics_refractive = True, False
    c.pixel_filter_type, c.filter_width, c.use_light_tree = "BOX", 1.0, True
    s.render.use_persistent_data = True
    s.render.film_transparent = True
    s.world = None
    s.render.resolution_percentage = 100
    s.render.use_border, s.render.use_crop_to_border = True, False
    f = s.render.image_settings
    if bpy.app.version >= (5, 0, 0):
        f.media_type = "MULTI_LAYER_IMAGE"
    f.file_format, f.color_depth, f.exr_codec = "OPEN_EXR_MULTILAYER", "16", "ZIPS"
    s.render.use_compositing = False
    return s


def vider():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.images):
        for d in list(coll):
            coll.remove(d)


class Noeuds:
    def __init__(self, nt):
        self.nt = nt
        nt.nodes.clear()

    def __call__(self, genre, **entrees):
        n = self.nt.nodes.new(genre)
        for k, v in entrees.items():
            self.mettre(n, k.replace("_", " "), v)
        return n

    def mettre(self, n, k, v):
        e = n.inputs[int(k)] if k.strip().isdigit() else n.inputs[k]
        if isinstance(v, bpy.types.NodeSocket):
            self.nt.links.new(v, e)
        else:
            e.default_value = v

    def attribut(self, nom, sortie="Fac"):
        a = self.nt.nodes.new("ShaderNodeAttribute")
        a.attribute_name = nom
        return a.outputs[sortie]

    def calcul(self, op, a, b=0.0):
        n = self.nt.nodes.new("ShaderNodeMath")
        n.operation = op
        for i, v in enumerate((a, b)):
            self.mettre(n, str(i), v)
        return n.outputs[0]


def image(nom, canaux):
    """Image flottante [n, n, 4] : ligne i en v, colonne j en u."""
    im = bpy.data.images.new(nom, canaux.shape[1], canaux.shape[0], alpha=False, float_buffer=True, is_data=True)
    im.pixels.foreach_set(canaux.astype(np.float32).ravel())
    im.update()
    return im


def tuiles(N, m, i, geo):
    """Format 2 (`labo/sim2`) : tuile A (relief propre) et tuile B (état), pesée par le masque `m`. Rend hauteur en mm, logarithmes de rugosité, de couleur et de F0."""
    total = {}
    uv = N.nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "mm"
    for couche in "AB":
        t = {k: geo[f"t{couche}{i}_{k}"] for k in "hrcs" if f"t{couche}{i}_{k}" in geo}
        if not t:
            continue
        n = next(iter(t.values())).shape[0]
        vec = N("ShaderNodeVectorMath")
        vec.operation = "SCALE"
        N.mettre(vec, "Vector", uv.outputs[0])
        vec.inputs["Scale"].default_value = 1 / m["cote" + couche]
        lots = [("hrs", np.stack([t.get(k, np.zeros((n, n))) for k in "hrs"] + [np.ones((n, n))], 2))] if set(t) - {"c"} else []
        if "c" in t:
            lots.append(("c", np.concatenate([t["c"], np.ones((n, n, 1))], 2)))
        for nom, x in lots:
            tx = N("ShaderNodeTexImage", Vector=vec.outputs[0])
            tx.image, tx.projection, tx.interpolation, tx.extension = image(f"t{couche}{i}{nom}", x), "FLAT", "Cubic", "REPEAT"
            if nom == "c":
                sorties = {"c": tx.outputs["Color"]}
            else:
                sep = N("ShaderNodeSeparateColor", Color=tx.outputs["Color"])
                sorties = {k: sep.outputs[j] for j, k in enumerate("hrs") if k in t}
            for k, x_ in sorties.items():
                if couche == "B":  # l'état ne compte que là où le masque le dit
                    if k == "c":
                        g = N("ShaderNodeVectorMath")
                        g.operation = "SCALE"
                        N.mettre(g, "Vector", x_)
                        N.mettre(g, "Scale", N.attribut("m"))
                        x_ = g.outputs[0]
                    else:
                        x_ = N.calcul("MULTIPLY", x_, N.attribut("m"))
                if k in total:
                    if k == "c":
                        g = N("ShaderNodeVectorMath")
                        g.operation = "ADD"
                        N.mettre(g, "0", total[k]), N.mettre(g, "1", x_)
                        x_ = g.outputs[0]
                    else:
                        x_ = N.calcul("ADD", total[k], x_)
                total[k] = x_
    return total


def fois_exp(N, couleur, log):
    """Couleur multipliée par l'exponentielle d'un logarithme, scalaire ou vecteur."""
    if log.type in ("RGBA", "VECTOR"):
        sep = N("ShaderNodeSeparateXYZ", **{"0": log})
        e = N("ShaderNodeCombineXYZ", **{str(k): N.calcul("EXPONENT", sep.outputs[k]) for k in range(3)}).outputs[0]
    else:
        x = N.calcul("EXPONENT", log)
        e = N("ShaderNodeCombineXYZ", **{str(k): x for k in range(3)}).outputs[0]
    g = N("ShaderNodeVectorMath")
    g.operation = "MULTIPLY"
    N.mettre(g, "0", couleur), N.mettre(g, "1", e)
    return g.outputs[0]


def matiere(m, i, tuile, geo=()):
    mat = bpy.data.materials.new(f"m{i}")
    mat.use_nodes = True
    mat.pass_index = i + 1
    N = Noeuds(mat.node_tree)
    rho, f0 = N.attribut("rho", "Color"), N.attribut("f0", "Color")
    normale, log_r = None, None
    if "uv" in geo:
        t = tuiles(N, m, i, geo)
        if "h" in t:
            b = N("ShaderNodeBump", Strength=1.0, Distance=1.0, Height=t["h"])
            if "Filter Width" in b.inputs:
                b.inputs["Filter Width"].default_value = 0.1
            normale = b.outputs[0]
            if m["creux"] and f"tA{i}_h" in geo:
                bas, haut = m["creux_bornes"]
                u = N("ShaderNodeMapRange", **{"From_Min": bas, "From_Max": haut, "To_Min": 1 - m["creux"], "To_Max": 1.0, "Value": t["h"]})
                mul = N("ShaderNodeVectorMath")
                mul.operation = "SCALE"
                N.mettre(mul, "Vector", rho)
                N.mettre(mul, "Scale", u.outputs[0])
                rho = mul.outputs[0]
        if "c" in t:
            rho = fois_exp(N, rho, t["c"])
        if "s" in t:
            f0 = fois_exp(N, f0, t["s"])
        log_r = t.get("r")
    if tuile is not None:
        im = bpy.data.images.new(f"h{i}", tuile.shape[1], tuile.shape[0], alpha=False, float_buffer=True, is_data=True)
        px = np.ones(tuile.size * 4, np.float32)
        for c in range(3):
            px[c::4] = tuile.ravel()
        im.pixels.foreach_set(px)
        im.update()
        coord = N("ShaderNodeTexCoord").outputs["Object"]
        v = N("ShaderNodeVectorMath")
        v.operation = "SCALE"
        N.mettre(v, "Vector", coord)
        v.inputs["Scale"].default_value = 1 / m["relief_mm"]
        tx = N("ShaderNodeTexImage", Vector=v.outputs[0])
        tx.image, tx.projection, tx.projection_blend, tx.interpolation = im, "BOX", 0.05, "Cubic"
        hauteur = N("ShaderNodeSeparateColor", Color=tx.outputs["Color"]).outputs[0]
        b = N("ShaderNodeBump", Strength=1.0, Distance=1.0, Height=hauteur)
        if "Filter Width" in b.inputs:
            b.inputs["Filter Width"].default_value = 0.3
        normale = b.outputs[0]
        if m["creux"]:  # les creux du relief sont plus sombres
            bas, haut = np.quantile(tuile, [0.02, 0.98])
            t = N("ShaderNodeMapRange", **{"From_Min": float(bas), "From_Max": float(haut), "To_Min": 1 - m["creux"], "To_Max": 1.0,
                                           "Value": hauteur})
            mul = N("ShaderNodeVectorMath")
            mul.operation = "SCALE"
            N.mettre(mul, "Vector", rho)
            N.mettre(mul, "Scale", t.outputs[0])
            rho = mul.outputs[0]
    if m.get("grain"):
        coord = N("ShaderNodeTexCoord").outputs["Object"]
        g = N("ShaderNodeTexNoise", Vector=coord, Scale=2.5, Detail=2.0)
        b = N("ShaderNodeBump", Strength=1.0, Distance=0.35 * m["grain"], Height=g.outputs[0])
        if normale is not None:
            N.mettre(b, "Normal", normale)
        normale = b.outputs[0]

    def principled(rugosite):
        if log_r is not None:
            rugosite = N.calcul("MINIMUM", N.calcul("MAXIMUM", N.calcul("MULTIPLY", rugosite, N.calcul("EXPONENT", log_r)), 0.03), 1.0)
        p = N("ShaderNodeBsdfPrincipled", Roughness=rugosite, IOR=1.5)
        p.distribution = "GGX"
        p.inputs["Metallic"].default_value = 1.0 if m["metal"] else 0.0
        N.mettre(p, "Base Color", f0 if m["metal"] else rho)
        if not m["metal"]:  # F0 suit les auréoles : 0,04 vaut un niveau de 0,5
            N.mettre(p, "Specular IOR Level", N.calcul("MINIMUM", N.calcul("DIVIDE", N("ShaderNodeSeparateColor", Color=f0).outputs[0], 0.08), 1.0))
            if "Diffuse Roughness" in p.inputs:
                p.inputs["Diffuse Roughness"].default_value = min(1.0, m["sigma"])
            if "sss_mm" in m:
                p.subsurface_method = "RANDOM_WALK"
                p.inputs["Subsurface Weight"].default_value = 1.0
                p.inputs["Subsurface Radius"].default_value = (1.0, 0.7, 0.5)
                p.inputs["Subsurface Scale"].default_value = m["sss_mm"]
        p.inputs["Sheen Weight"].default_value = m["sheen"]
        p.inputs["Sheen Roughness"].default_value = m.get("sheen_r", 0.4)
        p.inputs["Coat Weight"].default_value = m["vernis"]
        p.inputs["Coat Roughness"].default_value = m.get("vernis_r", 0.06)
        p.inputs["Anisotropic"].default_value = m["aniso"]
        if m["aniso"] and "tan" in geo:
            N.mettre(p, "Tangent", N.attribut("tan", "Vector"))
        if normale is not None:
            N.mettre(p, "Normal", normale)
        return p.outputs[0]

    s = principled(N.attribut("r1"))
    if m["w2"] > 0:
        s = N("ShaderNodeMixShader", **{"0": m["w2"], "1": s, "2": principled(N.attribut("r2"))}).outputs[0]
    if m["metal"] and m["fond"] > 0:
        d = N("ShaderNodeBsdfDiffuse", Color=rho)
        if normale is not None:
            N.mettre(d, "Normal", normale)
        s = N("ShaderNodeAddShader", **{"0": s, "1": d.outputs[0]}).outputs[0]
    N("ShaderNodeOutputMaterial", Surface=s)
    aov(N, 1.0)
    return mat


def aov(N, valeur):
    a = N("ShaderNodeOutputAOV")
    a.aov_name = "objet"
    a.inputs["Value"].default_value = valeur


def objet(geo, mats):
    v, f = geo["v"], geo["f"]
    me = bpy.data.meshes.new("objet")
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", v.ravel())
    me.loops.add(f.size)
    me.loops.foreach_set("vertex_index", f.ravel())
    me.polygons.add(len(f))
    me.polygons.foreach_set("loop_start", np.arange(0, f.size, 3, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(f), 3, np.int32))
    me.update()
    me.polygons.foreach_set("material_index", geo["e"].astype(np.int32))
    lisse = np.ones(len(f), bool)
    me.polygons.foreach_set("use_smooth", lisse)
    if "n" in geo:
        me.normals_split_custom_set_from_vertices(geo["n"].tolist())
    for nom in ("rho", "f0"):
        a = me.color_attributes.new(nom, "FLOAT_COLOR", "CORNER")
        a.data.foreach_set("color", np.concatenate([geo[nom].astype(np.float32), np.ones((f.size, 1), np.float32)], 1).ravel())
    for nom in ("r1", "r2"):
        a = me.attributes.new(nom, "FLOAT", "CORNER")
        a.data.foreach_set("value", geo[nom].astype(np.float32))
    ob = bpy.data.objects.new("objet", me)
    bpy.context.scene.collection.objects.link(ob)
    if "uv" in geo:
        couche = me.uv_layers.new(name="mm")
        couche.data.foreach_set("uv", geo["uv"].astype(np.float32).ravel())
        a = me.attributes.new("m", "FLOAT", "CORNER")
        a.data.foreach_set("value", geo["m"].astype(np.float32))
    if "tan" in geo:
        a = me.attributes.new("tan", "FLOAT_VECTOR", "CORNER")
        a.data.foreach_set("vector", geo["tan"].astype(np.float32).ravel())
    for i, m in enumerate(mats):
        me.materials.append(matiere(m, i, geo.get(f"relief{i}"), geo))
    return ob


def support(s, cible):
    n = 96
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    x = np.stack([cible[0] + s["rayon"] * np.cos(t), cible[1] + s["rayon"] * np.sin(t), np.full(n, s["z"])], 1)
    me = bpy.data.meshes.new("support")
    me.from_pydata(x.tolist(), [], [tuple(range(n))])
    ob = bpy.data.objects.new("support", me)
    bpy.context.scene.collection.objects.link(ob)
    mat = bpy.data.materials.new("support")
    mat.use_nodes = True
    N = Noeuds(mat.node_tree)
    a = s["albedo"]
    N("ShaderNodeOutputMaterial", Surface=N("ShaderNodeBsdfDiffuse", Color=(a, a, a, 1.0)).outputs[0])
    aov(N, 0.0)
    me.materials.append(mat)


def leds(d):
    obs = []
    for j, I0 in enumerate(d["I0"]):
        lum = bpy.data.lights.new(f"led{j:02d}", "POINT")
        lum.energy, lum.shadow_soft_size, lum.use_soft_falloff, lum.use_nodes = 4 * np.pi * I0, 0.0, False, True
        N = Noeuds(lum.node_tree)
        z = N("ShaderNodeSeparateXYZ", **{"0": N("ShaderNodeTexCoord").outputs["Normal"]}).outputs["Z"]
        force = N.calcul("POWER", N.calcul("MAXIMUM", N.calcul("MULTIPLY", z, -1.0), 0.0), d["mu"][j])
        N("ShaderNodeOutputLight", Surface=N("ShaderNodeEmission", Color=(1, 1, 1, 1), Strength=force).outputs[0])
        ob = bpy.data.objects.new(f"led{j:02d}", lum)
        ob.visible_camera = False
        ob.lightgroup = f"led{j:02d}"
        bpy.context.scene.collection.objects.link(ob)
        obs.append(ob)
    return obs


def repere(z):
    z = z / np.linalg.norm(z)
    x = np.cross([0.0, 1.0, 0.0] if abs(z[1]) < 0.9 else [1.0, 0.0, 0.0], z)
    x /= np.linalg.norm(x)
    return np.stack([x, np.cross(z, x), z], 1)


def poser(ob, R, t):
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = R, t
    ob.matrix_world = Matrix(M.tolist())


def rendre(dossier, s, args):
    d = json.loads((dossier / "scene.json").read_text())
    with np.load(dossier / "geo.npz") as z:
        geo = {k: z[k] for k in z.files}
    vider()
    vl = s.view_layers[0]
    vl.use_pass_combined, vl.use_pass_z, vl.use_pass_material_index = True, False, False
    if not vl.aovs:
        a = vl.aovs.add()
        a.name, a.type = "objet", "VALUE"
    L = len(d["I0"])
    while len(vl.lightgroups):
        vl.active_lightgroup_index = 0
        bpy.ops.scene.view_layer_remove_lightgroup()
    for j in range(L):
        vl.lightgroups.add(name=f"led{j:02d}")
    objet(geo, d["mats"])
    if d["support"]:
        support(d["support"], d["cible"])
    n = d["cote"]
    W, H = d.get("taille_image", [n, n])
    cx, cy = d.get("centre_image", [n / 2 - 0.5, n / 2 - 0.5])
    s.render.resolution_x, s.render.resolution_y = W, H
    s.render.use_crop_to_border = "taille_image" in d
    s.cycles.seed = (d["graine"] + args.graine) % 2**31
    s.cycles.samples = max(192, round(args.echantillons * min(1.0, (380 / n) ** 2)))  # grande image : une cellule moyenne plusieurs pixels
    cam = bpy.data.cameras.new("cam")
    cam.sensor_fit, cam.sensor_width, cam.lens, cam.clip_start, cam.clip_end = "HORIZONTAL", 36.0, 36.0 * d["focale"] / W, 20.0, 5000.0
    cam.shift_x, cam.shift_y = -(cx - W / 2 + 0.5) / W, (cy - H / 2 + 0.5) / W
    oc = bpy.data.objects.new("cam", cam)
    s.collection.objects.link(oc)
    s.camera = oc
    lampes = leds(d)
    P, A = np.array(d["led_pos"]), np.array(d["led_axe"])
    for k in range(min(args.poses, len(d["C"]))):
        R, C = np.array(d["R"][k]), np.array(d["C"][k])
        poser(oc, R @ np.diag([1.0, -1.0, -1.0]), C)
        for ob, p, a in zip(lampes, P, A):
            poser(ob, repere(-(R @ a)), C + R @ p)  # la lampe éclaire vers son -z
        r = s.render
        if "cadres" in d:  # fenêtre exacte, en pixels : l'image écrite se réduit à elle
            x0, y0, x1, y1 = d["cadres"][k]
            r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = (x0 + 1e-3) / W, (x1 + 1e-3) / W, 1 - (y1 - 1e-3) / H, 1 - (y0 - 1e-3) / H
        else:
            q = (geo["v"] - C) @ R
            u = d["focale"] * q[:, :2] / q[:, 2:] / n + 0.5
            (x0, y0), (x1, y1) = np.clip(u.min(0) - 4 / n, 0, 1), np.clip(u.max(0) + 4 / n, 0, 1)
            r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = x0, x1, 1 - y1, 1 - y0
        r.filepath = str(dossier / f"{args.prefixe}_{k}.exr")
        # Cycles garde la scène entre les poses, puis l'oublie : sinon des lampes ou des matières passent d'une scène à la suivante (E077)
        r.use_persistent_data = k + 1 < min(args.poses, len(d["C"]))
        bpy.ops.render.render(write_still=True)
    (dossier / ("rendu" if args.prefixe == "pose" else f"rendu_{args.prefixe}")).touch()


def main():
    args = arguments()
    s = cycles(args)
    i, n = map(int, args.part.split("/"))
    while True:
        faire = [x for x in sorted(args.dossier.glob("[0-9]*"), key=lambda x: (int(x.name) < 90000, x.name)) if int(x.name) % n == i and (x / "scene.json").exists()
                 and not (x / ("rendu" if args.prefixe == "pose" else f"rendu_{args.prefixe}")).exists()]
        for x in faire:
            while args.attendre and sum(not (y.parent / "extrait").exists() for y in args.dossier.glob("*/rendu")) > 40:
                time.sleep(2)  # l'extraction a du retard : le disque ne doit pas se remplir
            t = time.time()
            try:
                rendre(x, s, args)
                print(f"RENDU {x.name} {time.time() - t:.1f} s", flush=True)
            except Exception as e:
                print(f"ECHEC {x.name} {type(e).__name__} {e}", flush=True)
                (x / "scene.json").rename(x / "scene.rate")
        if not args.attendre or (args.dossier / "fini").exists():
            break
        if not faire:
            time.sleep(2)


main()
