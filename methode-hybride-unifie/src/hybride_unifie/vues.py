"""Choix des vues par couverture des reflets, à budget de poses fixé.

La règle historique écarte les caméras les unes des autres sans regarder la surface. Une zone visible
depuis la pose cible peut alors n'avoir aucune mesure près de son reflet, donc aucun indice de matériau.
Ici, on choisit les poses qui apportent le plus de mesures proches du reflet sur la surface visible.
Seuls le maillage, les caméras et les LED calibrées servent. Aucune image, aucune annotation (P8).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from hybride_unifie.raycast import (
    DECALAGE_RAYON_MM,
    MARGE_DIST_LED_MM,
    MeshRaycaster,
    estimer_plateau,
    normer,
    ombre_plateau,
)

STRATEGIES = ("reparties", "reflets")
# Tranches étroites du réseau (gnn.types.TRANCHES_DEFAUT), là où deux brillances se distinguent.
BORNES_REFLET_DEG = (0.0, 3.5, 7.0, 12.0, 19.0)
# Deux mesures par tranche, une pour chacun des deux plis statistiques du réseau.
MESURES_UTILES = 2


def compter_mesures_reflet(
    scene: Any,
    raycaster: MeshRaycaster,
    points: np.ndarray,
    normales: np.ndarray,
    n_geo: np.ndarray,
    *,
    pose_cible: int = 0,
    bornes_deg: tuple[float, ...] = BORNES_REFLET_DEG,
    nl_min: float = 0.20,
    nv_min: float = 0.15,
) -> np.ndarray:
    """Compte, par pose, point et tranche de theta_h, les LED éclairant le point sans ombre `[P, N, B]`."""
    n_poses, n_pts, n_tr = len(scene.C), len(points), len(bornes_deg) - 1
    comptes = np.zeros((n_poses, n_pts, n_tr), dtype=np.uint8)
    u_up, z_sol, centre = estimer_plateau(scene.C, np.asarray(scene.maillage.vertices))
    cos_max = float(np.cos(np.radians(bornes_deg[-1])))
    for k in range(n_poses):
        vers_cam = scene.C[k] - points
        dist = np.linalg.norm(vers_cam, axis=1)
        v = vers_cam / np.maximum(dist[:, None], 1e-9)
        pc = -vers_cam @ scene.R[k]
        with np.errstate(divide="ignore", invalid="ignore"):
            x = scene.f * pc[:, 0] / pc[:, 2] + scene.cx
            y = scene.f * pc[:, 1] / pc[:, 2] + scene.cy
        vis = (
            (pc[:, 2] > 0) & ((normales * v).sum(1) >= nv_min) & ((n_geo * v).sum(1) > 0.05)
            & (x >= 0) & (x <= scene.largeur - 1) & (y >= 0) & (y <= scene.hauteur - 1)
        )
        i = np.flatnonzero(vis)
        if k != pose_cible and len(i):
            cache, _, _ = raycaster.first_hit(
                points[i] + DECALAGE_RAYON_MM * n_geo[i], v[i], max_dist=dist[i] - MARGE_DIST_LED_MM
            )
            i = i[~cache]
        if not len(i):
            continue
        sources = scene.C[k] + scene.led_pos @ scene.R[k].T
        l_vec = sources[None] - points[i, None]
        d_led = np.linalg.norm(l_vec, axis=-1)
        l_dir = l_vec / np.maximum(d_led[..., None], 1e-9)
        cos_h = (normer(l_dir + v[i, None]) * normales[i, None]).sum(-1)
        ok = (
            (cos_h > cos_max) & ((l_dir * normales[i, None]).sum(-1) >= nl_min)
            & ((l_dir * n_geo[i, None]).sum(-1) > 0.02) & ~scene.exclues[k][None]
        )
        ii, ll = np.nonzero(ok)
        if not len(ii):
            continue
        orig = points[i[ii]] + DECALAGE_RAYON_MM * n_geo[i[ii]]
        ombre, _, _ = raycaster.first_hit(orig, l_dir[ii, ll], max_dist=d_led[ii, ll] - MARGE_DIST_LED_MM)
        ombre |= ombre_plateau(orig, l_dir[ii, ll], d_led[ii, ll], u_up, z_sol, centre)
        ii, ll = ii[~ombre], ll[~ombre]
        theta = np.degrees(np.arccos(np.clip(cos_h[ii, ll], -1.0, 1.0)))
        tr = np.clip(np.searchsorted(bornes_deg, theta, side="right") - 1, 0, n_tr - 1)
        np.add.at(comptes[k], (i[ii], tr), 1)
    return comptes


def selection_gloutonne(
    comptes: np.ndarray, pose_cible: int, n_vues: int, ordre_repli: list[int], utiles: int = MESURES_UTILES
) -> list[int]:
    """Ajoute à chaque tour la pose au plus grand gain de mesures utiles.

    L'utilité plafonne à `utiles` mesures par point et par tranche. Elle est sous-modulaire, le choix
    glouton atteint donc au moins 63 % de l'optimum. Sans gain restant, on suit `ordre_repli`.
    """
    n_vues = min(int(n_vues), len(comptes))
    choisies = [int(pose_cible)]
    acquis = np.minimum(comptes[pose_cible], utiles).astype(np.int16)
    while len(choisies) < n_vues:
        libres = [k for k in range(len(comptes)) if k not in choisies]
        gains = [int((np.minimum(acquis + comptes[k], utiles) - acquis).sum()) for k in libres]
        if max(gains) > 0:
            k = libres[int(np.argmax(gains))]
        else:
            k = next((q for q in ordre_repli if q not in choisies), libres[0])
        choisies.append(k)
        acquis = np.minimum(acquis + comptes[k], utiles).astype(np.int16)
    return choisies


def surface_visible(scene: Any, raycaster: MeshRaycaster, pose_cible: int, n_max: int = 4000):
    """Points visibles depuis la pose cible, tirés régulièrement parmi les pixels du masque."""
    vy, vx = np.nonzero(scene.masque(pose_cible))
    pas = np.unique(np.linspace(0, len(vy) - 1, min(n_max, len(vy))).astype(np.int64))
    vy, vx = vy[pas], vx[pas]
    local = np.stack([(vx - scene.cx) / scene.f, (vy - scene.cy) / scene.f, np.ones(len(vx))], axis=1)
    dirs = normer(local @ scene.R[pose_cible].T)
    orig = np.broadcast_to(scene.C[pose_cible], dirs.shape)
    touche, t, faces = raycaster.first_hit(orig, dirs)
    points = orig[touche] + t[touche, None] * dirs[touche]
    if getattr(scene, "sphere_centre", None) is not None:
        n_geo = normer(points - scene.sphere_centre)
    else:
        tri = np.asarray(scene.maillage.vertices, dtype=np.float64)[np.asarray(scene.maillage.faces[faces[touche]])]
        n_geo = normer(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]))
        n_geo[(n_geo * dirs[touche]).sum(1) > 0] *= -1.0
    return points, n_geo


def choisir_poses(
    jeu: str, objet: str, tier: str, n_vues: int, pose_cible: int = 0, strategie: str = "reflets",
    ray_backend: str = "auto",
) -> tuple[list[int], dict[str, Any]]:
    """Poses communes au réseau, à la physique et au corridor, avec la couverture obtenue."""
    from hybride_unifie.cache import charger_scene, selectionner_poses
    from hybride_unifie.fusion import _lisser_normales_local
    from hybride_unifie.garde import GARDE_VERITE

    if strategie not in STRATEGIES:
        raise ValueError(f"Stratégie de vues inconnue {strategie!r}")
    with GARDE_VERITE:
        scene = charger_scene(jeu, objet, tier=tier)
        reparties = selectionner_poses(scene.C, pose_cible=pose_cible, n_vues=n_vues)
        raycaster = MeshRaycaster(scene.maillage, backend=ray_backend)
        points, n_geo = surface_visible(scene, raycaster, pose_cible)
        normales = n_geo if scene.est_sphere else _lisser_normales_local(scene.maillage, points, n_geo)
        comptes = compter_mesures_reflet(scene, raycaster, points, normales, n_geo, pose_cible=pose_cible)
    poses = reparties if strategie == "reparties" or n_vues <= 1 else selection_gloutonne(
        comptes, pose_cible, n_vues, reparties
    )

    def couverture(p: list[int]) -> list[float]:
        return [round(float(x), 4) for x in (comptes[p].sum(0) > 0).mean(0)]

    return poses, {
        "strategie": strategie, "poses": poses, "bornes_deg": list(BORNES_REFLET_DEG),
        "couverture": couverture(poses), "couverture_reparties": couverture(reparties),
        "couverture_toutes_poses": couverture(list(range(len(comptes)))),
    }
