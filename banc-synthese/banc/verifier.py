"""Contrôles d'une scène rendue : radiométrie, somme des LED, caméras, lecture par une méthode, vérité terrain, bruit.

Écrit `verite/controles.json`. Chaque contrôle renvoie ses chiffres et un verdict.
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import trimesh
from scipy.ndimage import binary_erosion
from trimesh.ray.ray_pyembree import RayMeshIntersector

from banc.commun import (N_LED, bruit_tier, dossier_vue, eclairement, lire_exr, lire_leds, lire_sfm, normer, racine,
                         synthetique)


def charger(scene):
    verite = synthetique() / scene / "verite"
    desc = json.loads((verite / "scene.json").read_text(encoding="utf-8"))
    return verite, desc


def leds_scene(desc):
    L = desc["leds"]
    return {"position": np.array(L["position_cam"]), "axe": np.array(L["axe_cam"]), "mu": np.array(L["mu"]),
            "I0": np.array(L["puissance"]) / (4 * np.pi * desc["exposition"]["k"])}


class Cam:
    def __init__(self, desc):
        c = desc["camera"]
        self.R = np.array([p["R"] for p in desc["poses"]])
        self.C = np.array([p["C"] for p in desc["poses"]])
        self.largeur, self.hauteur = c["largeur"], c["hauteur"]
        self.f = c["focale_mm"] * self.largeur / c["capteur_mm"]
        self.cx = self.largeur / 2 - c["shift_x"] * self.largeur - 0.5
        self.cy = self.hauteur / 2 + c["shift_y"] * self.largeur - 0.5


def rayons_pixels(cam, k, px, py):
    d = np.c_[(px - cam.cx) / cam.f, (py - cam.cy) / cam.f, np.ones(len(px))] @ cam.R[k].T
    return normer(d)


def verite_pose(brut, k):
    canaux = lire_exr(brut / f"pose_{k:02d}" / "verite.exr")
    sortie = {}
    for nom in sorted(canaux):
        couche, _, canal = nom.partition(".")
        sortie.setdefault(couche, []).append((canal, canaux[nom]))
    return {c: (v[0][1] if len(v) == 1 and v[0][1].ndim == 2 else
                v[0][1] if len(v) == 1 else np.stack([x for _, x in sorted(v)], -1)) for c, v in sortie.items()}


def cache_par_plateau(desc, cam, leds, k, P):
    """Vrai si le segment du point à la LED traverse le disque du plateau. Forme [P, 30]."""
    c0, haut, rayon = np.array(desc["plateau"]["centre"]), np.array(desc["plateau"]["axe"]), desc["plateau"]["rayon"]
    S = cam.C[k] + leds["position"] @ cam.R[k].T
    hp, hs = (P - c0) @ haut, (S - c0) @ haut
    t = hp[:, None] / np.where(hp[:, None] - hs[None] != 0, hp[:, None] - hs[None], np.inf)
    X = P[:, None] + t[..., None] * (S[None] - P[:, None])
    r = X - c0
    r -= (r @ haut)[..., None] * haut
    return (hs[None] < 0) & (hp[:, None] > 0) & (np.linalg.norm(r, axis=-1) < rayon)


def radiometrie(scene, brut, poses):
    """Sphère mate : pixels contre albédo/π k couleur Σ E n·l, LED par LED, hémisphère haut seulement."""
    verite, desc = charger(scene)
    g = np.load(verite / "geometrie.npz")
    centre = g["sommets"].mean(0)
    rayon = np.linalg.norm(g["sommets"] - centre, axis=1).mean()
    haut = np.array(desc["plateau"]["axe"])
    rho = 0.5
    k_exp = desc["exposition"]["k"]
    couleur = np.array(desc["leds"]["couleur"])
    cam, leds = Cam(desc), leds_scene(desc)
    rapports = [[] for _ in range(N_LED)]
    for k in poses:
        v = verite_pose(brut, k)
        dedans = binary_erosion(v["objet"] > 0.999, iterations=2)
        py, px = np.nonzero(dedans)
        d = rayons_pixels(cam, k, px.astype(float), py.astype(float))
        oc = cam.C[k] - centre
        b = d @ oc
        disc = b**2 - (oc @ oc - rayon**2)
        t = -b - np.sqrt(np.maximum(disc, 0))
        P = cam.C[k] + t[:, None] * d
        n = normer(P - centre)
        garde = (disc > 0) & (n @ haut > 0.2)
        P, n, px, py = P[garde], n[garde], px[garde], py[garde]
        E, l, _ = eclairement(cam, leds, k, P)
        nl = np.clip((l * n[:, None]).sum(-1), 0, None)
        prevu = k_exp * rho / np.pi * E * nl * ~cache_par_plateau(desc, cam, leds, k, P)
        for j in range(N_LED):
            image = lire_exr(brut / f"pose_{k:02d}" / f"led_{j:02d}.exr")[py, px]
            s = prevu[:, j] > 0.2 * prevu[:, j].max()
            if s.sum() > 50:
                rapports[j].append((image[s].sum(0), (prevu[s, j, None] * couleur).sum(0), s.sum()))
    par_led = np.array([sum(a for a, _, _ in r) / sum(b for _, b, _ in r) for r in rapports if r])
    mesure = sum(a for r in rapports for a, _, _ in r)
    prevu_total = sum(b for r in rapports for _, b, _ in r)
    resultat = {
        "poses": poses,
        "rapport_moyen_par_canal": (mesure / prevu_total).tolist(),
        "rapport_par_led_min_max": [float(par_led.min()), float(par_led.max())],
        "rapport_par_led_ecart_type": float(par_led.mean(1).std()),
        "n_leds": len(par_led),
        "rapport_par_led": par_led.mean(1).round(4).tolist(),
        "n_pixels_led": int(sum(n for r in rapports for _, _, n in r)),
    }
    resultat["ok"] = bool(np.all(np.abs(np.array(resultat["rapport_moyen_par_canal"]) - 1) < 0.01))
    return resultat


def somme(scene, brut, poses):
    ecarts = []
    for k in poses:
        d = brut / f"pose_{k:02d}"
        s = sum(lire_exr(d / f"led_{j:02d}.exr").astype(np.float64) for j in range(N_LED))
        t = lire_exr(d / "toutes.exr").astype(np.float64)
        m = t > 1e-3
        ecarts.append(np.abs(s[m] - t[m]) / t[m])
    e = np.concatenate(ecarts)
    return {"ecart_relatif_median": float(np.median(e)), "ecart_relatif_q99": float(np.percentile(e, 99)),
            "ok": bool(np.percentile(e, 99) < 0.01)}


def bruit_mc(scene, brut, poses, brut2=None):
    """Bruit de Monte-Carlo par LED (deux graines) rapporté au bruit de capteur de MARTINE au même niveau."""
    reglages = json.loads((synthetique() / "sources" / "reglages_martine.json").read_text(encoding="utf-8"))
    _, desc = charger(scene)
    bruit = bruit_tier(reglages, desc.get("tier", "d8"))
    a, b = np.array(bruit["a"]), np.array(bruit["b"])
    rapports, relatifs = [], []
    for k in poses:
        objet = binary_erosion(verite_pose(brut, k)["objet"] > 0.999, iterations=1)
        for j in range(N_LED):
            I1 = lire_exr(brut / f"pose_{k:02d}" / f"led_{j:02d}.exr")[objet].astype(np.float64)
            I2 = lire_exr(brut2 / f"pose_{k:02d}" / f"led_{j:02d}.exr")[objet].astype(np.float64)
            m = (I1 + I2) / 2
            s = np.all(m > 0.002, 1)
            if s.sum() < 100:
                continue
            ecart = np.abs(I1[s] - I2[s]) / np.sqrt(2)
            capteur = np.sqrt(a + b * m[s])
            rapports.append(1.4826 * np.median(ecart / capteur, 0))
            relatifs.append(1.4826 * np.median(ecart / m[s], 0))
    rapports, relatifs = np.array(rapports), np.array(relatifs)
    return {
        "mc_sur_capteur_median": np.median(rapports, 0).tolist(),
        "mc_sur_capteur_q90": np.percentile(rapports, 90, 0).tolist(),
        "mc_relatif_median": np.median(relatifs, 0).tolist(),
        "n_images": len(rapports),
        "ok": bool(np.median(rapports) < 0.5),
    }


def lancer_rayons(sfm_cam, k, maillage, rayons, sous=2, cadre=None):
    """Rayons par les sous-pixels d'un cadre, avec les caméras du sfm.json écrit. Renvoie la face touchée ou -1."""
    x0, x1, y0, y1 = cadre
    decal = (np.arange(sous) + 0.5) / sous - 0.5
    xs = (np.arange(x0, x1)[:, None] + decal).ravel()
    ys = (np.arange(y0, y1)[:, None] + decal).ravel()
    gx, gy = np.meshgrid(xs, ys)
    d = normer(np.c_[(gx.ravel() - sfm_cam.cx) / sfm_cam.f, (gy.ravel() - sfm_cam.cy) / sfm_cam.f,
                     np.ones(gx.size)] @ sfm_cam.R[k].T)
    o = np.broadcast_to(sfm_cam.C[k], d.shape)
    face = np.full(gx.size, -1)
    i_face, i_rayon = rayons.intersects_id(o, d, multiple_hits=False)[:2]
    face[i_rayon] = i_face
    return face.reshape(gy.shape)


def cameras_et_verite(scene, brut, poses):
    """Silhouette et matériau du maillage exact, lancés avec le sfm.json écrit, contre le masque et materiau.png."""
    import matplotlib.image as mpimg
    verite, desc = charger(scene)
    dossier = synthetique() / scene
    tier = desc.get("tier", "d8")
    sfm_cam = lire_sfm(dossier / "mvps" / tier / "sfm.json")
    maillage = trimesh.load(verite / "maillage_exact.ply", process=False)
    rayons = RayMeshIntersector(maillage)
    materiau_face = np.load(verite / "materiau_faces.npy")
    iou, decalages, accords, sous = [], [], [], 4
    for k in poses:
        c = desc["cadres"][k]
        cadre = (c["x0"], c["x1"], c["y0"], c["y1"])
        face = lancer_rayons(sfm_cam, k, maillage, rayons, sous, cadre)
        h, w = c["y1"] - c["y0"], c["x1"] - c["x0"]
        couverture = (face >= 0).reshape(h, sous, w, sous).mean((1, 3))
        objet = verite_pose(brut, k)["objet"][c["y0"]:c["y1"], c["x0"]:c["x1"]]
        masque = mpimg.imread(dossier / "mvps" / tier / "masks" / f"pose_{k:02d}.png")[c["y0"]:c["y1"], c["x0"]:c["x1"]] > 0.5
        a, b = couverture > 0.5, masque
        iou.append((a & b).sum() / (a | b).sum())
        yy, xx = np.mgrid[:h, :w]
        centre = lambda m: np.array([(xx * m).sum(), (yy * m).sum()]) / m.sum()
        decalages.append(centre(objet) - centre(couverture))
        centre_face = face[sous // 2::sous, sous // 2::sous]
        attendu = np.where(centre_face >= 0, materiau_face[np.maximum(centre_face, 0)], 0)
        lu = mpimg.imread(dossier_vue(verite, desc, k) / "materiau.png")
        lu = np.rint(lu * 255).astype(int) if lu.dtype != np.uint8 else lu.astype(int)
        pur = mpimg.imread(dossier_vue(verite, desc, k) / "purete.png")[c["y0"]:c["y1"], c["x0"]:c["x1"]] > 0.5
        lu = lu[c["y0"]:c["y1"], c["x0"]:c["x1"]]
        accords.append(((lu == attendu)[pur].mean(), (lu == attendu)[attendu > 0].mean()))
    decalages, accords = np.array(decalages), np.array(accords)
    resultat = {
        "poses": poses,
        "iou_silhouette_min": float(np.min(iou)),
        "decalage_centre_px_moyen": decalages.mean(0).tolist(),
        "decalage_centre_px_max": float(np.abs(decalages).max()),
        "accord_materiau_pixels_purs_min": float(accords[:, 0].min()),
        "accord_materiau_tous_pixels_min": float(accords[:, 1].min()),
    }
    resultat["ok"] = bool(resultat["iou_silhouette_min"] > 0.99 and resultat["decalage_centre_px_max"] < 0.1
                          and resultat["accord_materiau_pixels_purs_min"] > 0.999)
    return resultat


def lecteur(scene, brut, poses, chemin_lecteur=None):
    """Scène relue par le lecteur de la méthode « ajustement physique », racine déplacée sur synthetic/.
    Sur une sphère de Lambert : rvb / (E n·l) doit valoir k couleur albédo / π."""
    spec = importlib.util.spec_from_file_location("mesures_methode", chemin_lecteur)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class Racine:
        def __truediv__(self, nom):
            return synthetique() if nom == "martine" else racine() / nom

    module.racine = lambda: Racine()
    _, desc = charger(scene)
    s = module.charger_scene(scene, "d8")
    points, normales, n_geo = module.echantillonner_points(s, 20000, 0, 0.25)
    attendu = desc["exposition"]["k"] * np.array(desc["leds"]["couleur"]) * 0.5 / np.pi
    rapports = []
    for k in poses:
        i, col = module.mesures_pose(s, k, points, normales, n_geo)
        bon = (col["drapeaux"] == 0) & (col["nl"] > 0.3)
        rapports.append(col["rvb_E"][bon] / col["nl"][bon][:, None] / attendu)
    r = np.concatenate(rapports)
    resultat = {"poses": poses, "n_mesures": len(r), "rapport_moyen": r.mean(0).tolist(),
                "rapport_median": np.median(r, 0).tolist(), "rapport_q05_q95": np.percentile(r, [5, 95], 0).tolist()}
    resultat["ok"] = bool(np.all(np.abs(r.mean(0) - 1) < 0.02))
    return resultat


def contre_martine(scene, brut, poses):
    """s05_rock contre les vraies images de rock (moins l'image noire), aux mêmes poses et LED.
    Si caméras, LED et plateau sont justes, le rapport réel / rendu ne dépend pas de la LED."""
    from banc.commun import martine
    import matplotlib.image as mpimg
    reel = martine() / "rock" / "mvps" / "d8"
    exclues = json.loads((martine() / "docs" / "mvps_led_exclusions.json").read_text(encoding="utf-8"))
    rapports, correlations = [], []
    for k in poses:
        objet = binary_erosion(verite_pose(brut, k)["objet"] > 0.999, iterations=3)
        masque = mpimg.imread(reel / "masks" / f"pose_{k:02d}.png")
        masque = (masque[..., 0] if masque.ndim == 3 else masque) > 0.5
        zone = objet & binary_erosion(masque, iterations=3)
        noire = lire_exr(reel / "dark" / f"pose_{k:02d}.exr")
        par_led = []
        for j in range(N_LED):
            if k in exclues["all_objects"]["leds"].get(str(j), []):
                continue
            r = (lire_exr(reel / "images" / f"pose_{k:02d}" / f"lighting_{j:02d}.exr") - noire)[zone].mean(1)
            s = lire_exr(brut / f"pose_{k:02d}" / f"led_{j:02d}.exr")[zone].mean(1)
            bon = s > 0.1 * np.median(s[s > 0])
            par_led.append(np.median(r[bon] / s[bon]))
            correlations.append(np.corrcoef(np.log(np.maximum(r[bon], 1e-5)), np.log(s[bon]))[0, 1])
        ligne = np.full(N_LED, np.nan)
        ligne[[j for j in range(N_LED) if k not in exclues["all_objects"]["leds"].get(str(j), [])]] = par_led
        rapports.append(ligne / np.nanmedian(ligne))
    rapports = np.array(rapports)
    entre_poses = np.nanstd(rapports, 0)
    resultat = {"poses": poses,
                "rapport_reel_sur_rendu_par_led": np.round(np.nanmean(rapports, 0), 3).tolist(),
                "ecart_type_entre_poses_par_led_median": float(np.nanmedian(entre_poses)),
                "ecart_type_entre_poses_par_led_max": float(np.nanmax(entre_poses)),
                "correlation_log_pixels_mediane": float(np.median(correlations)),
                "lecture": "un écart qui suit la LED et pas la pose vient de l'intensité réelle de la LED, pas de la "
                           "géométrie : il est propre à MARTINE et le banc ne le reproduit pas"}
    resultat["ok"] = bool(resultat["ecart_type_entre_poses_par_led_median"] < 0.03)
    return resultat


CONTROLES = {"contre_martine": contre_martine, "radiometrie": radiometrie, "somme": somme, "bruit_mc": bruit_mc, "cameras_et_verite": cameras_et_verite,
             "lecteur": lecteur}


def principal():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scene")
    ap.add_argument("--brut")
    ap.add_argument("--poses", type=int, nargs="*", default=[0])
    ap.add_argument("--brut2", help="second rendu, autre graine, pour le bruit de Monte-Carlo")
    ap.add_argument("--lecteur", help="mesures.py de la méthode « ajustement physique », pour le contrôle lecteur")
    ap.add_argument("--controles", nargs="*", default=["radiometrie", "somme"])
    a = ap.parse_args()
    verite, _ = charger(a.scene)
    brut = Path(a.brut) if a.brut else verite / "brut"
    sortie = verite / "controles.json"
    resultats = json.loads(sortie.read_text(encoding="utf-8")) if sortie.exists() else {}
    for nom in a.controles:
        options = {"brut2": Path(a.brut2)} if nom == "bruit_mc" else {}
        if nom == "lecteur":
            options = {"chemin_lecteur": a.lecteur}
        resultats[nom] = CONTROLES[nom](a.scene, brut, a.poses, **options)
        print(nom, json.dumps(resultats[nom], ensure_ascii=False))
    sortie.write_text(json.dumps(resultats, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()
