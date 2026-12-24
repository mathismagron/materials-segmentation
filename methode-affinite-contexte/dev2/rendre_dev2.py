"""Rend une scène de dev2 avec `banc-synthese/blender/rendre.py`, sans le modifier. Trois réglages de matière que le banc
n'a pas sont ajoutés aux nœuds qu'il construit : vernis transparent, métal brossé, rugosité donnée par sommet.

Mêmes arguments que `rendre.py` :
    blender -b --factory-startup --python-exit-code 1 -P rendre_dev2.py -- <dossier verite> [--gpu] [--poses 0 8 ...]
"""

import importlib.util
from pathlib import Path

ICI = Path(__file__).resolve().parent
A_COTE = ICI / "rendre.py"  # sur la machine louée, les deux fichiers sont dans le même dossier
CHEMIN = A_COTE if A_COTE.exists() else ICI.parents[1] / "banc-synthese" / "blender" / "rendre.py"
specification = importlib.util.spec_from_file_location("rendre_banc", CHEMIN)
banc = importlib.util.module_from_spec(specification)
specification.loader.exec_module(banc)
materiau_du_banc = banc.materiau_texture


def materiau(m, indice, textures, dossier):
    mat = materiau_du_banc(m, indice, textures, dossier)
    nt = mat.node_tree
    p = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    if m.get("vernis"):
        p.inputs["Coat Weight"].default_value = m["vernis"]
        p.inputs["Coat Roughness"].default_value = m["vernis_rugosite"]
    if m.get("anisotropie"):
        p.inputs["Anisotropic"].default_value = m["anisotropie"]
        tangente = nt.nodes.new("ShaderNodeTangent")
        tangente.direction_type = "UV_MAP"
        tangente.uv_map = "UVMap"
        nt.links.new(tangente.outputs["Tangent"], p.inputs["Tangent"])
    if m.get("rugosite_variable"):
        attribut = nt.nodes.new("ShaderNodeAttribute")
        attribut.attribute_name = "rugosite"
        sortie = next(n for n in nt.nodes if n.type == "OUTPUT_AOV" and n.aov_name == "rugosite")
        nt.links.new(attribut.outputs["Fac"], p.inputs["Roughness"])
        nt.links.new(attribut.outputs["Fac"], sortie.inputs["Value"])
    return mat


banc.materiau_texture = materiau
banc.principal()
