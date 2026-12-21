"""Mesures par point sur un objet de MARTINE. Format de la table : docs/mesures-par-point.md."""

import argparse
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import matplotlib.image as mpimg
import numpy as np
import OpenEXR
import trimesh
from scipy.spatial import cKDTree

try:
    from trimesh.ray.ray_pyembree import RayMeshIntersector
except Exception:  # Vulcan sans embreex : repli Moller-Trumbore par lots (jamais rtree, OOM > 48 Go)
    RayMeshIntersector = None  # type: ignore


class _BatchedRayIntersector:
    """Lancer de rayons borne en memoire sans `rtree` (Moller-Trumbore par lots de triangles)."""

    def __init__(self, maillage: trimesh.Trimesh, lot_faces: int = 200_000, lot_rayons: int = 4096) -> None:
        self._verts = np.ascontiguousarray(maillage.vertices, dtype=np.float32)
        self._faces = np.ascontiguousarray(maillage.faces, dtype=np.int32)
        self._lot_faces = int(lot_faces)
        self._lot_rayons = int(lot_rayons)

    def _intersecter_lot(self, orig: np.ndarray, dirs: np.ndarray, max_t: np.ndarray | None = None):
        n_r = len(orig)
        best_t = np.full(n_r, np.inf, dtype=np.float64) if max_t is None else max_t.astype(np.float64).copy()
        best_f = np.full(n_r, -1, dtype=np.int64)
        o64 = np.asarray(orig, dtype=np.float64)
        d64 = np.asarray(dirs, dtype=np.float64)
        # Boites englobantes des rayons pour pre-filtrage rapide par lot de triangles
        for f0 in range(0, len(self._faces), self._lot_faces):
            fc = self._faces[f0 : f0 + self._lot_faces]
            v0 = self._verts[fc[:, 0]].astype(np.float64)
            v1 = self._verts[fc[:, 1]].astype(np.float64)
            v2 = self._verts[fc[:, 2]].astype(np.float64)
            e1 = v1 - v0
            e2 = v2 - v0
            bmin = np.minimum(np.minimum(v0, v1), v2)
            bmax = np.maximum(np.maximum(v0, v1), v2)
            # Test vectorise par paquets de rayons (memoire strictement bornee)
            for r0 in range(0, n_r, 64):
                r1 = min(n_r, r0 + 64)
                ro = o64[r0:r1]
                rd = d64[r0:r1]
                inv_d = np.where(np.abs(rd) > 1e-12, 1.0 / np.where(np.abs(rd) > 1e-12, rd, 1.0), 1e12)
                for k in range(r1 - r0):
                    rk = r0 + k
                    # Filtre AABB rapide sur le lot de triangles
                    t1_b = (bmin - ro[k]) * inv_d[k]
                    t2_b = (bmax - ro[k]) * inv_d[k]
                    tmin = np.maximum.reduce(np.minimum(t1_b, t2_b), axis=1)
                    tmax = np.minimum.reduce(np.maximum(t1_b, t2_b), axis=1)
                    cand = np.flatnonzero((tmax >= np.maximum(tmin, 1e-6)) & (tmin < best_t[rk]))
                    if cand.size == 0:
                        continue
                    e1c, e2c, v0c = e1[cand], e2[cand], v0[cand]
                    pvec = np.cross(rd[k], e2c)
                    det = (e1c * pvec).sum(axis=1)
                    ok = np.abs(det) > 1e-12
                    if not ok.any():
                        continue
                    inv_det = 1.0 / det[ok]
                    tvec = ro[k] - v0c[ok]
                    u = (tvec * pvec[ok]).sum(axis=1) * inv_det
                    ok2 = (u >= -1e-6) & (u <= 1.0 + 1e-6)
                    if not ok2.any():
                        continue
                    qvec = np.cross(tvec[ok2], e1c[ok][ok2])
                    v = (rd[k] * qvec).sum(axis=1) * inv_det[ok2]
                    ok3 = (v >= -1e-6) & (u[ok2] + v <= 1.0 + 1e-6)
                    if not ok3.any():
                        continue
                    t_hit = (e2c[ok][ok2][ok3] * qvec[ok3]).sum(axis=1) * inv_det[ok2][ok3]
                    ok4 = (t_hit > 1e-6) & (t_hit < best_t[rk])
                    if ok4.any():
                        j_min = int(np.argmin(t_hit[ok4]))
                        best_t[rk] = float(t_hit[ok4][j_min])
                        best_f[rk] = int(f0 + cand[ok][ok2][ok3][ok4][j_min])
        return best_t, best_f

    def intersects_location(self, ray_origins: np.ndarray, ray_directions: np.ndarray, multiple_hits: bool = False):
        best_t, best_f = self._intersecter_lot(ray_origins, ray_directions)
        idx = np.flatnonzero(best_f >= 0)
        locs = np.asarray(ray_origins, dtype=np.float64)[idx] + best_t[idx, None] * np.asarray(ray_directions, dtype=np.float64)[idx]
        return locs, idx, best_f[idx]

    def intersects_any(self, ray_origins: np.ndarray, ray_directions: np.ndarray) -> np.ndarray:
        _, best_f = self._intersecter_lot(ray_origins, ray_directions)
        return best_f >= 0


def _creer_intersecteur(maillage: trimesh.Trimesh):
    if RayMeshIntersector is not None:
        return RayMeshIntersector(maillage)
    return _BatchedRayIntersector(maillage)

W = np.diag([1.0, -1.0, -1.0])
OMBRE, NL_NEGATIF, SATURE, LED_EXCLUE = 1, 2, 4, 8
N_LED = 30
DECALAGE_RAYON = 0.05  # mm, départ des rayons au-dessus de la surface (une demi-arête du maillage scanné)


def racine():
    return Path(os.environ["MATERIALS_SEG_DATA"])


def lire_exr(chemin):
    return OpenEXR.File(str(chemin)).channels()["RGB"].pixels.astype(np.float32)


@dataclass
class Scene:
    objet: str
    dossier: Path
    R: np.ndarray
    C: np.ndarray
    f: float
    cx: float
    cy: float
    largeur: int
    hauteur: int
    led_pos: np.ndarray
    led_axe: np.ndarray
    led_mu: np.ndarray
    led_i0: np.ndarray
    exclues: np.ndarray
    maillage: trimesh.Trimesh
    rayons: RayMeshIntersector

    @cached_property
    def arbre_faces(self):
        return cKDTree(self.maillage.triangles_center)

    def masque(self, k):
        return mpimg.imread(self.dossier / "masks" / f"pose_{k:02d}.png") > 0.5

    def image(self, k, led):
        return lire_exr(self.dossier / "images" / f"pose_{k:02d}" / f"lighting_{led:02d}.exr")

    def noire(self, k):
        return lire_exr(self.dossier / "dark" / f"pose_{k:02d}.exr")


def charger_scene(objet, tier="d8", retournement_w=True, modele_led="anisotropic", decalage_led=0, base=None, jeu="martine"):
    """Caméras et LED d'un objet. Les trois options servent aux contre-épreuves, `base` évite de recharger le maillage.

    `jeu` : sous-dossier de `MATERIALS_SEG_DATA` au format de MARTINE, par exemple `synthetic` pour le banc. Ce qui
    manque est téléchargé d'abord (`matseg.sources`).
    """
    from matseg.sources import assurer

    assurer(jeu, objet, tier)
    martine = racine() / jeu
    dossier = martine / objet / "mvps" / tier
    sfm = json.loads((dossier / "sfm.json").read_text())
    transformations = {p["poseId"]: p["pose"]["transform"] for p in sfm["poses"]}
    vues = {int(re.search(r"pose_(\d+)", v["path"]).group(1)): v for v in sfm["views"]}
    n_poses = len(vues)
    assert sorted(vues) == list(range(n_poses))
    assert len({v["intrinsicId"] for v in vues.values()}) == 1
    intr = next(i for i in sfm["intrinsics"] if i["intrinsicId"] == vues[0]["intrinsicId"])
    largeur, hauteur = int(intr["width"]), int(intr["height"])
    M = W if retournement_w else np.eye(3)
    R = np.stack([M @ np.array(transformations[vues[k]["poseId"]]["rotation"], float).reshape(3, 3) for k in range(n_poses)])
    C = np.stack([M @ np.array(transformations[vues[k]["poseId"]]["center"], float) for k in range(n_poses)])

    leds = json.loads((martine / "calibration" / "lights" / f"{modele_led}.json").read_text())["leds"]
    n_led = len(leds)
    assert [d["index"] for d in leds] == list(range(n_led))
    if decalage_led != 0 and n_led == N_LED and [d["ring"] for d in leds] == [i // 10 for i in range(N_LED)]:
        ordre = np.arange(N_LED) // 10 * 10 + (np.arange(N_LED) % 10 + decalage_led) % 10
        leds = [leds[i] for i in ordre]

    exclusions = json.loads((martine / "docs" / "mvps_led_exclusions.json").read_text())
    exclues = np.zeros((n_poses, n_led), bool)
    listes = [exclusions["all_objects"]["leds"], exclusions["per_object"]["objects"].get(objet, {})]
    for liste in listes:
        for led, poses in liste.items():
            led_i = int(led)
            if 0 <= led_i < n_led:
                exclues[poses, led_i] = True

    if base is None:
        maillage = trimesh.load(martine / objet / "gt" / "gt.ply", process=False)
        rayons = _creer_intersecteur(maillage)
    else:
        maillage, rayons = base.maillage, base.rayons
    return Scene(
        objet=objet,
        dossier=dossier,
        R=R,
        C=C,
        f=float(intr["focalLength"]) * largeur / float(intr["sensorWidth"]),
        cx=largeur / 2 + float(intr["principalPoint"][0]),
        cy=hauteur / 2 + float(intr["principalPoint"][1]),
        largeur=largeur,
        hauteur=hauteur,
        led_pos=np.array([d["position"] for d in leds]),
        led_axe=np.array([d.get("axis", [0.0, 0.0, 1.0]) for d in leds]),
        led_mu=np.array([d.get("mu", 0.0) for d in leds]),
        led_i0=np.array([d["I0"] for d in leds]),
        exclues=exclues,
        maillage=maillage,
        rayons=rayons,
    )


def normer(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def lisser_normales(scene, points, n_geo, rayon):
    """Moyenne des normales des faces à moins de `rayon` du point, pondérée par l'aire."""
    voisins = scene.arbre_faces.query_ball_point(points, rayon, workers=-1)
    nombre = np.fromiter(map(len, voisins), int, len(voisins))
    i = np.repeat(np.arange(len(points)), nombre)
    j = np.concatenate(voisins).astype(int) if nombre.sum() else np.zeros(0, int)
    nf = scene.maillage.face_normals[j]
    poids = scene.maillage.area_faces[j] * ((nf * n_geo[i]).sum(1) > 0)
    n = np.zeros((len(points), 3))
    np.add.at(n, i, nf * poids[:, None])
    vide = np.linalg.norm(n, axis=1) == 0
    n[vide] = n_geo[vide]
    return normer(n)


def echantillonner_points(scene, n, graine=0, rayon_normale=0.25):
    """Points tirés uniformément en aire sur le maillage, normale lissée et normale de la face."""
    points, faces = trimesh.sample.sample_surface(scene.maillage, n, seed=graine)[:2]
    points = np.asarray(points)
    n_geo = np.asarray(scene.maillage.face_normals[faces])
    return points, lisser_normales(scene, points, n_geo, rayon_normale), n_geo


def projeter(scene, k, points):
    pc = (points - scene.C[k]) @ scene.R[k]
    with np.errstate(divide="ignore", invalid="ignore"):
        xy = scene.f * pc[:, :2] / pc[:, 2:3] + [scene.cx, scene.cy]
    return xy, pc[:, 2]


def occultes(scene, origines, n_geo, directions, distances=None):
    if len(origines) == 0:
        return np.zeros(0, bool)
    orig = origines + DECALAGE_RAYON * n_geo
    any_hit = scene.rayons.intersects_any(orig, directions)
    if distances is None or not any_hit.any():
        return any_hit
    idx_h = np.flatnonzero(any_hit)
    locs, sub_ray, _ = scene.rayons.intersects_location(orig[idx_h], directions[idx_h], multiple_hits=False)
    occ = np.zeros(len(origines), bool)
    if len(sub_ray):
        orig_h = orig[idx_h[sub_ray]]
        dist_h = np.asarray(distances)[idx_h[sub_ray]]
        t_hit = np.linalg.norm(locs - orig_h, axis=1)
        occ[idx_h[sub_ray[t_hit < dist_h - 2.0 * DECALAGE_RAYON]]] = True
    return occ


def visibles(scene, k, points, normales, n_geo, dans_masque=True):
    """Devant la caméra, de face, les 4 pixels voisins dans le masque, non occulté par le maillage."""
    xy, z = projeter(scene, k, points)
    v = normer(scene.C[k] - points)
    ok = (z > 0) & ((n_geo * v).sum(1) > 0) & ((normales * v).sum(1) > 0)
    ok &= (xy[:, 0] >= 0) & (xy[:, 0] < scene.largeur - 1) & (xy[:, 1] >= 0) & (xy[:, 1] < scene.hauteur - 1)
    if dans_masque:
        masque = scene.masque(k)
        x0, y0 = np.floor(xy[ok]).astype(int).T
        ok[ok] = masque[y0, x0] & masque[y0, x0 + 1] & masque[y0 + 1, x0] & masque[y0 + 1, x0 + 1]
    i = np.flatnonzero(ok)
    ok[i[occultes(scene, points[i], n_geo[i], v[i])]] = False
    return ok, xy


def bilineaire(image, xy):
    """Valeur interpolée et maximum des 4 pixels voisins, tous canaux confondus."""
    x0, y0 = np.floor(xy).astype(int).T
    a, b = (xy[:, 0] - x0)[:, None], (xy[:, 1] - y0)[:, None]
    coins = [image[y0, x0], image[y0, x0 + 1], image[y0 + 1, x0], image[y0 + 1, x0 + 1]]
    valeur = (coins[0] * (1 - a) + coins[1] * a) * (1 - b) + (coins[2] * (1 - a) + coins[3] * a) * b
    return valeur, np.max(coins, axis=(0, 2))


def mesures_pose(scene, k, points, normales, n_geo, visible=None, soustraire_noir=True, seuil_saturation=0.9):
    """Mesures des points visibles à la pose k sous les 30 LED. Renvoie leurs indices et les colonnes de la table."""
    if visible is None:
        visible = visibles(scene, k, points, normales, n_geo)[0]
    i = np.flatnonzero(visible)
    p, n, ng = points[i], normales[i], n_geo[i]
    xy = projeter(scene, k, p)[0]
    v = normer(scene.C[k] - p)
    sources = scene.C[k] + scene.led_pos @ scene.R[k].T
    axes = scene.led_axe @ scene.R[k].T

    l = sources[None] - p[:, None]
    d = np.linalg.norm(l, axis=-1)
    l /= d[..., None]
    E = scene.led_i0 * np.clip(-(l * axes).sum(-1), 0, None) ** scene.led_mu / d**2
    nl = (l * n[:, None]).sum(-1)
    h = normer(l + v[:, None])

    n_led = len(scene.led_pos)
    drapeaux = np.zeros((len(i), n_led), np.uint8)
    drapeaux[nl <= 0] |= NL_NEGATIF
    face_eclairee = (l * ng[:, None]).sum(-1) > 0
    drapeaux[(nl > 0) & ~face_eclairee] |= OMBRE
    ii, ll = np.nonzero((nl > 0) & face_eclairee)
    occ = occultes(scene, p[ii], ng[ii], l[ii, ll], distances=d[ii, ll])
    drapeaux[ii[occ], ll[occ]] |= OMBRE
    drapeaux[:, scene.exclues[k, :n_led]] |= LED_EXCLUE

    rvb = np.empty((len(i), n_led, 3), np.float32)

    def _echantillonner_led(led: int) -> tuple[int, np.ndarray, np.ndarray]:
        img = scene.image(k, led)
        val, maxi = bilineaire(img, xy)
        return led, val, maxi

    with ThreadPoolExecutor(4) as fils:
        for led, val, maxi in fils.map(_echantillonner_led, range(n_led)):
            rvb[:, led] = val
            drapeaux[maxi >= seuil_saturation, led] |= SATURE
    if soustraire_noir:
        rvb -= bilineaire(scene.noire(k), xy)[0][:, None]
    rvb_E = np.divide(rvb, E[..., None], out=np.zeros_like(rvb), where=E[..., None] > 0)

    return i, {
        "obs_pixel": xy,
        "nv": (n * v).sum(-1),
        "l": l,
        "d": d,
        "E": E,
        "nl": nl,
        "nh": (h * n[:, None]).sum(-1),
        "angle_lh": np.degrees(np.arccos(np.clip((l * h).sum(-1), -1, 1))),
        "rvb": rvb,
        "rvb_E": rvb_E,
        "drapeaux": drapeaux,
    }


def _ordonner(colonne, ordre, tampon=2**30):
    """Remettre une colonne en ordre par point. La copie temporaire porte au plus sur quelques LED à la fois."""
    if colonne.ndim == 1 or colonne.nbytes <= tampon:
        colonne[:] = colonne[ordre]
        return
    pas = max(1, tampon // (colonne.nbytes // colonne.shape[1]))
    for j in range(0, colonne.shape[1], pas):
        colonne[:, j : j + pas] = colonne[ordre, j : j + pas]


def rassembler(scene, points, normales, n_geo, poses=None, dossier=None, journal=None, **options):
    """Table des mesures, triée par point puis par pose. En mémoire, ou en fichiers .npy si `dossier` est donné."""
    poses = list(range(len(scene.C))) if poses is None else list(dict.fromkeys(poses))
    vis = np.zeros((len(points), len(scene.C)), bool)
    for k in poses:
        vis[:, k] = visibles(scene, k, points, normales, n_geo)[0]
    obs_point, obs_pose = np.nonzero(vis)
    table = {
        "debut": np.searchsorted(obs_point, np.arange(len(points) + 1)),
        "obs_point": obs_point.astype(np.int32),
        "obs_pose": obs_pose.astype(np.uint8),
    }
    # Sur disque, écrire chaque pose d'un seul tenant. Sinon chaque pose salit à nouveau
    # presque toutes les pages de toutes les colonnes. Une seule permutation à la fin.
    ordre = np.empty(len(obs_point), dtype=np.intp) if dossier is not None else None
    debut = 0
    for k in poses:
        i, colonnes = mesures_pose(scene, k, points, normales, n_geo, visible=vis[:, k], **options)
        lignes = np.flatnonzero(obs_pose == k)
        assert np.array_equal(obs_point[lignes], i)
        if ordre is not None:
            fin = debut + len(i)
            ordre[lignes] = np.arange(debut, fin)
            lignes = slice(debut, fin)
            debut = fin
        for nom, valeurs in colonnes.items():
            if nom not in table:
                forme = (len(obs_point), *valeurs.shape[1:])
                dtype = np.uint8 if nom == "drapeaux" else np.float32
                if dossier is None:
                    table[nom] = np.zeros(forme, dtype)
                else:
                    table[nom] = np.lib.format.open_memmap(dossier / f"{nom}.npy", "w+", dtype, forme)
            table[nom][lignes] = valeurs
        if journal:
            journal(f"pose {k:02d} : {len(i)} points visibles")
    if dossier is not None:
        for nom in ("debut", "obs_point", "obs_pose"):
            np.save(dossier / f"{nom}.npy", table[nom])
        for colonne in table.values():
            if isinstance(colonne, np.memmap):
                _ordonner(colonne, ordre)
                colonne.flush()
    return table


def plus_proche_gt(objet, points):
    """Indice du point de gt_pcd.npy le plus proche, pour reporter ses masques et ses attributs."""
    nuage = np.load(racine() / "martine" / objet / "gt" / "gt_pcd.npy")
    return cKDTree(nuage).query(points, workers=-1)[1]


def dossier_table(objet, tier, n_points):
    return racine() / "derived" / "mesures" / f"{objet}_{tier}_{n_points}"


def construire_table(objet, tier="d8", n_points=50000, graine=0, rayon_normale=0.25, seuil_saturation=0.9, poses=None):
    dossier = dossier_table(objet, tier, n_points)
    dossier.mkdir(parents=True, exist_ok=True)
    scene = charger_scene(objet, tier)
    points, normales, n_geo = echantillonner_points(scene, n_points, graine, rayon_normale)
    np.save(dossier / "points.npy", points.astype(np.float32))
    np.save(dossier / "normales.npy", normales.astype(np.float32))
    proche = plus_proche_gt(objet, points)
    masques = sorted((racine() / "martine" / objet / "gt" / "challenges").glob("*.npy"))
    for chemin in masques:
        np.save(dossier / f"masque_{chemin.stem}.npy", np.load(chemin)[proche])
    table = rassembler(
        scene, points, normales, n_geo, poses, dossier, journal=print, seuil_saturation=seuil_saturation
    )
    meta = {
        "objet": objet,
        "tier": tier,
        "n_points": n_points,
        "graine": graine,
        "rayon_normale_mm": rayon_normale,
        "seuil_saturation": seuil_saturation,
        "decalage_rayon_mm": DECALAGE_RAYON,
        "n_poses": len(scene.C),
        "n_obs": len(table["obs_point"]),
        "drapeaux": {"ombre": OMBRE, "nl_negatif": NL_NEGATIF, "sature": SATURE, "led_exclue": LED_EXCLUE},
        "masques": [c.stem for c in masques],
    }
    (dossier / "meta.json").write_text(json.dumps(meta, indent=1))
    return dossier


def charger_table(dossier):
    """Colonnes de la table, ouvertes sans les charger en mémoire, et `meta`."""
    table = {c.stem: np.load(c, mmap_mode="r") for c in Path(dossier).glob("*.npy")}
    table["meta"] = json.loads((Path(dossier) / "meta.json").read_text())
    return table


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--objet", default="lego")
    ap.add_argument("--tier", default="d8")
    ap.add_argument("--points", type=int, default=50000)
    ap.add_argument("--graine", type=int, default=0)
    ap.add_argument("--rayon-normale", type=float, default=0.25, help="mm, 0,25 pour un pixel de 0,5 mm en d8")
    ap.add_argument("--seuil-saturation", type=float, default=0.9)
    ap.add_argument("--poses", type=int, nargs="*", help="toutes par défaut")
    a = ap.parse_args()
    print(construire_table(a.objet, a.tier, a.points, a.graine, a.rayon_normale, a.seuil_saturation, a.poses))
