"""Prépare une scène pour Blender : `verite/scene.json` (dispositif, matériaux, cadres) et `verite/geometrie.npz`."""

import argparse
import json
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

import numpy as np
import trimesh

from banc.commun import OBJET_MODELE, cameras_banc, lire_leds, marge_fond, projeter, sources, synthetique
from banc.scenes import SCENES

RAYON_LED_MM = 0.0
RAYON_PLATEAU_MM = 350.0
MARGE_CADRE_EN_PLUS_PX = 8


def version_code():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=Path(__file__).parent).stdout.strip()
    except OSError:
        return "inconnue"


def reglages():
    return json.loads((sources() / "reglages_martine.json").read_text(encoding="utf-8"))


def base_et_haut(r):
    haut = np.array(r["plateau"]["axe"])
    rock = trimesh.load(sources() / "rock_decime.ply", process=False)
    c = np.asarray(rock.vertices).mean(0)
    return c - (c @ haut - r["plateau"]["hauteur"]) * haut, haut


def cadres(cam, sommets, marge):
    sortie = []
    for k in range(len(cam.C)):
        xy, z = projeter(cam, k, sommets)
        assert np.all(z > 0)
        x0, y0 = np.floor(xy.min(0) - marge).astype(int)
        x1, y1 = np.ceil(xy.max(0) + marge).astype(int)
        dedans = x0 >= 0 and y0 >= 0 and x1 < cam.largeur and y1 < cam.hauteur
        sortie.append({"x0": int(max(x0, 0)), "x1": int(min(x1, cam.largeur)), "y0": int(max(y0, 0)),
                       "y1": int(min(y1, cam.hauteur)),
                       "objet_entier": bool(dedans)})
    return sortie


ABAISSEMENT_PLATEAU_MM = 12.0
ECHANTILLONS_DEFAUT = 4096
ECHANTILLONS = {"s07_bol": 65536}


def controler_etiquettes(scene):
    """Une étiquette par face, chaque matériau utilisé, une couleur par face : sinon la scène est refusée."""
    n = len(scene.faces)
    m = np.asarray(scene.materiau_face)
    erreurs = []
    if m.shape != (n,):
        erreurs.append(f"{m.shape} étiquettes pour {n} faces")
    elif m.min() < 0 or m.max() >= len(scene.materiaux):
        erreurs.append(f"étiquettes hors de 0..{len(scene.materiaux) - 1} : {m.min()}..{m.max()}")
    elif len(np.unique(m)) != len(scene.materiaux):
        erreurs.append(f"matériaux jamais utilisés : {sorted(set(range(len(scene.materiaux))) - set(np.unique(m)))}")
    if np.shape(scene.couleur_face) != (n, 3):
        erreurs.append(f"couleurs {np.shape(scene.couleur_face)} pour {n} faces")
    if scene.maillage_donne is not None and not np.array_equal(scene.maillage_donne[1], scene.faces):
        erreurs.append("le maillage donné n'a pas les mêmes faces que le maillage exact")
    if erreurs:
        raise ValueError(f"{scene.nom} : " + " ; ".join(erreurs))


def preparer(nom, echantillons, graine):
    r = reglages()
    base, haut = base_et_haut(r)
    base = base - ABAISSEMENT_PLATEAU_MM * haut
    scene = SCENES[nom](base, haut)
    controler_etiquettes(scene)
    cam = cameras_banc(scene.tier)
    leds = lire_leds()
    dossier = synthetique() / scene.nom / "verite"
    dossier.mkdir(parents=True, exist_ok=True)

    rugosite = scene.rugosite_coin if scene.rugosite_coin is not None else np.zeros((0, 3))
    normales = scene.normales_sommets if scene.normales_sommets is not None else np.zeros((0, 3))
    if scene.tier == "d8" and not scene.verite_par_tier:
        coins = (scene.couleur_coin if scene.couleur_coin is not None
                 else np.repeat(scene.couleur_face, 3, axis=0).reshape(-1, 3, 3))
        np.savez(dossier / "geometrie.npz", sommets=scene.sommets, faces=scene.faces.astype(np.int32),
                 materiau_face=scene.materiau_face.astype(np.int32), couleur_coin=coins.astype(np.float32),
                 rugosite_coin=rugosite.astype(np.float32), normales_sommets=normales, lisse=scene.lisse)
    else:
        coins = scene.couleur_coin if scene.couleur_coin is not None else np.zeros((0, 3, 3))
        en_plus = {}
        if scene.uv_coin is not None:
            en_plus["uv_coin"] = scene.uv_coin.astype(np.float32)
        if scene.variante_face is not None:
            en_plus["variante_face"] = scene.variante_face.astype(np.int32)
        np.savez_compressed(dossier / "geometrie.npz", sommets=scene.sommets.astype(np.float32),
                            faces=scene.faces.astype(np.int32), materiau_face=scene.materiau_face.astype(np.int32),
                            couleur_coin=coins.astype(np.float32), couleur_face=scene.couleur_face.astype(np.float32),
                            rugosite_coin=rugosite.astype(np.float32), normales_sommets=normales.astype(np.float32),
                            lisse=scene.lisse, **en_plus)
    if scene.textures:
        (dossier / "textures").mkdir(exist_ok=True)
        for nom, source in scene.textures.items():
            shutil.copyfile(source, dossier / "textures" / nom)
    if scene.maillage_donne is not None:
        np.savez_compressed(dossier / "maillage_donne.npz", sommets=scene.maillage_donne[0].astype(np.float32),
                            faces=scene.maillage_donne[1].astype(np.int32))
    k = r["k"]
    description = {
        "nom": scene.nom,
        "piege": scene.piege,
        "notes": scene.notes,
        "version_code": version_code(),
        "graine": graine,
        "echantillons": echantillons or scene.echantillons or ECHANTILLONS.get(nom, ECHANTILLONS_DEFAUT),
        "caustiques": 0,
        "moities": 1,
        "par_led": scene.par_led,
        "flou_brillant": scene.flou_brillant,
        "ecretage_indirect": scene.ecretage_indirect,
        "adaptatif_seuil": scene.adaptatif_seuil,
        "adaptatif_min": scene.adaptatif_min,
        "objet_modele": OBJET_MODELE,
        "tier": scene.tier,
        "blender": scene.blender,
        "verite_par_tier": scene.verite_par_tier,
        "camera": {
            "largeur": cam.largeur, "hauteur": cam.hauteur, "focale_mm": cam.focale_mm, "capteur_mm": cam.capteur_mm,
            "shift_x": -(cam.pp[0] + 0.5) / cam.largeur, "shift_y": (cam.pp[1] + 0.5) / cam.largeur,
        },
        "poses": [{"R": cam.R[i].tolist(), "C": cam.C[i].tolist()} for i in range(len(cam.C))],
        "leds": {
            "position_cam": leds["position"].tolist(), "axe_cam": leds["axe"].tolist(), "mu": leds["mu"].tolist(),
            "puissance": (4 * np.pi * k * leds["I0"]).tolist(), "couleur": r["couleur_led"], "rayon": RAYON_LED_MM,
        },
        "exposition": {"k": k, "regle": "pixel = k couleur_led albédo/π I0 max(0, a·u)^mu n·l / d², d en mm"},
        "plateau": {"centre": base.tolist(), "axe": haut.tolist(), "rayon": RAYON_PLATEAU_MM,
                    "albedo": r["albedo_plateau"]},
        "materiaux": [asdict(m) for m in scene.materiaux],
        "variantes": scene.variantes or [],
        "rebonds_transmission": scene.rebonds_transmission,
        "cadres": cadres(cam, scene.sommets, marge_fond(scene.tier) + MARGE_CADRE_EN_PLUS_PX),
    }
    (dossier / "scene.json").write_text(json.dumps(description, indent=1, ensure_ascii=False), encoding="utf-8")
    hors = [i for i, c in enumerate(description["cadres"]) if not c["objet_entier"]]
    print(f"{scene.nom} : {len(scene.faces)} faces, {len(scene.materiaux)} matériaux, poses où l'objet sort du "
          f"cadre : {hors or 'aucune'}")
    return dossier


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scene", choices=sorted(SCENES))
    ap.add_argument("--echantillons", type=int, default=0, help="par défaut 4096, 65536 pour le bol")
    ap.add_argument("--graine", type=int, default=1)
    a = ap.parse_args()
    print(preparer(a.scene, a.echantillons, a.graine))
