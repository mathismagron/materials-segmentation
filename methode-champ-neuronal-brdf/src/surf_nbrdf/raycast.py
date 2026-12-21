"""Lancer de rayons (Embree local + Moller-Trumbore GPU par lots sans `rtree`), ombres portees et BVH 2 rebonds.

Corrige les pieges identifies dans l'autopsie V1 et les retours Vulcan :
- Clamp strict `0 < t < d_led - 0.1 mm` pour les ombres portees vers les LED proches.
- Occlusion geometrique du plateau tournant estimee automatiquement depuis les poses cameras (P8).
- Normales lissees preservant les aretes vives (`cos >= 0.85`), sans ecraser `s04_facettes`.
- Transport de cavite 2 rebonds pre-trace :
  - `D->D` : 64 rayons hemispheriques ponderes cosinus -> matrice creuse sur 512 macro-facettes + AO.
  - `D->S` : cone miroir (centre + anneau 4 deg + anneau 12 deg) par vue pour `s07_bol`.
- Repli GPU PyTorch Moller-Trumbore par lots borne en memoire (aucun `rtree` OOM sur Vulcan).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

DECALAGE_RAYON_MM = 0.05
MARGE_DIST_LED_MM = 0.15


def normer(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


class _PyTorchRayIntersector:
    """Lancer de rayons Moller-Trumbore par lots sur GPU/CPU (zero `rtree`, memoire bornee).

    Pre-filtre par boites englobantes de paquets de triangles (mini-BVH plat a 1 niveau) afin
    de rester rapide et sous 4 Go VRAM meme sur des maillages de 300k triangles sur Vulcan.
    """

    def __init__(self, vertices: np.ndarray, faces: np.ndarray, device: str = "cuda") -> None:
        import torch

        self.torch = torch
        self.device = torch.device(device if (device == "cuda" and torch.cuda.is_available()) else "cpu")
        verts = np.asarray(vertices, dtype=np.float32)
        fcs = np.asarray(faces, dtype=np.int64)
        v0 = verts[fcs[:, 0]]
        v1 = verts[fcs[:, 1]]
        v2 = verts[fcs[:, 2]]
        # Trier les triangles le long de l'axe principal pour des boites de paquets compactes
        centres = (v0 + v1 + v2) / 3.0
        axe = int(np.argmax(np.ptp(centres, axis=0)))
        ordre = np.argsort(centres[:, axe])
        self.ordre = ordre
        self.v0 = torch.from_numpy(v0[ordre]).to(self.device)
        self.e1 = torch.from_numpy((v1 - v0)[ordre]).to(self.device)
        self.e2 = torch.from_numpy((v2 - v0)[ordre]).to(self.device)
        self.n_faces = len(fcs)
        self.tri_chunk = 8192
        n_blocks = (self.n_faces + self.tri_chunk - 1) // self.tri_chunk
        bmin = np.zeros((n_blocks, 3), dtype=np.float32)
        bmax = np.zeros((n_blocks, 3), dtype=np.float32)
        v0o, v1o, v2o = v0[ordre], v1[ordre], v2[ordre]
        for b in range(n_blocks):
            s = slice(b * self.tri_chunk, min((b + 1) * self.tri_chunk, self.n_faces))
            pts_b = np.concatenate([v0o[s], v1o[s], v2o[s]], axis=0)
            bmin[b] = pts_b.min(axis=0) - 1e-3
            bmax[b] = pts_b.max(axis=0) + 1e-3
        self.bmin = torch.from_numpy(bmin).to(self.device)
        self.bmax = torch.from_numpy(bmax).to(self.device)

    def _ray_aabb(self, o, inv_d, t_max):
        t1 = (self.bmin[None, :, :] - o[:, None, :]) * inv_d[:, None, :]
        t2 = (self.bmax[None, :, :] - o[:, None, :]) * inv_d[:, None, :]
        tmin = self.torch.minimum(t1, t2).amax(dim=-1)
        tmax = self.torch.maximum(t1, t2).amin(dim=-1)
        return (tmax >= self.torch.clamp(tmin, min=0.0)) & (tmin <= t_max[:, None])

    def first_hit(
        self,
        origins: np.ndarray,
        directions: np.ndarray,
        max_dist: np.ndarray | None = None,
        ray_batch: int = 2048,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Renvoie `(t_hit [N], face_idx [N])` avec `face_idx = -1` si aucun impact dans `(0, max_dist)`."""
        torch = self.torch
        n_rays = len(origins)
        t_out = np.full(n_rays, np.inf, dtype=np.float32)
        f_out = np.full(n_rays, -1, dtype=np.int64)
        if n_rays == 0:
            return t_out, f_out

        o_all = np.asarray(origins, dtype=np.float32)
        d_all = normer(np.asarray(directions, dtype=np.float64)).astype(np.float32)
        md_all = (
            np.asarray(max_dist, dtype=np.float32)
            if max_dist is not None
            else np.full(n_rays, 1e9, dtype=np.float32)
        )
        n_blocks = len(self.bmin)
        eps = 1e-7

        with torch.no_grad():
            for start in range(0, n_rays, ray_batch):
                end = min(start + ray_batch, n_rays)
                o = torch.from_numpy(o_all[start:end]).to(self.device)
                d = torch.from_numpy(d_all[start:end]).to(self.device)
                t_best = torch.from_numpy(md_all[start:end]).to(self.device)
                f_best = torch.full((end - start,), -1, dtype=torch.int64, device=self.device)
                inv_d = 1.0 / torch.where(d.abs() > 1e-9, d, torch.full_like(d, 1e-9))
                blk_mask = self._ray_aabb(o, inv_d, t_best)

                for b in range(n_blocks):
                    active = torch.nonzero(blk_mask[:, b], as_tuple=False).squeeze(-1)
                    if active.numel() == 0:
                        continue
                    s0 = b * self.tri_chunk
                    s1 = min(s0 + self.tri_chunk, self.n_faces)
                    v0 = self.v0[s0:s1]
                    e1 = self.e1[s0:s1]
                    e2 = self.e2[s0:s1]
                    oa = o[active]
                    da = d[active]
                    # Moller-Trumbore vectorise [Na, Nt, 3]
                    h = torch.cross(da[:, None, :], e2[None, :, :], dim=-1)
                    a = (e1[None, :, :] * h).sum(dim=-1)
                    valid = a.abs() > eps
                    f_inv = torch.where(valid, 1.0 / torch.where(valid, a, torch.ones_like(a)), torch.zeros_like(a))
                    s_vec = oa[:, None, :] - v0[None, :, :]
                    u = f_inv * (s_vec * h).sum(dim=-1)
                    valid &= (u >= 0.0) & (u <= 1.0)
                    q = torch.cross(s_vec, e1[None, :, :], dim=-1)
                    v = f_inv * (da[:, None, :] * q).sum(dim=-1)
                    valid &= (v >= 0.0) & ((u + v) <= 1.0)
                    t = f_inv * (e2[None, :, :] * q).sum(dim=-1)
                    valid &= (t > 1e-5) & (t < t_best[active, None])
                    t_masked = torch.where(valid, t, torch.full_like(t, 1e30))
                    t_min, idx_min = t_masked.min(dim=1)
                    hit = t_min < t_best[active]
                    if hit.any():
                        act_hit = active[hit]
                        t_best[act_hit] = t_min[hit]
                        f_best[act_hit] = s0 + idx_min[hit]

                f_cpu = f_best.cpu().numpy()
                hit_m = f_cpu >= 0
                if hit_m.any():
                    f_out[start:end][hit_m] = self.ordre[f_cpu[hit_m]]
                    t_out[start:end][hit_m] = t_best.cpu().numpy()[hit_m]
        return t_out, f_out


class MeshRaycaster:
    """Interface unifiee de lancer de rayons (`embreex` par defaut, repli GPU Moller-Trumbore sans `rtree`)."""

    def __init__(self, mesh: Any, backend: str = "auto") -> None:
        self.mesh = mesh
        self.backend = backend
        self._embree = None
        self._gpu = None
        if backend in ("auto", "embree"):
            try:
                from trimesh.ray.ray_pyembree import RayMeshIntersector

                self._embree = RayMeshIntersector(mesh)
                self.backend = "embree"
            except Exception:
                if backend == "embree":
                    raise
        if self._embree is None:
            dev = "cuda" if backend in ("auto", "gpu", "cuda") else "cpu"
            self._gpu = _PyTorchRayIntersector(mesh.vertices, mesh.faces, device=dev)
            self.backend = f"pytorch-{self._gpu.device.type}"

    def first_hit(
        self,
        origins: np.ndarray,
        directions: np.ndarray,
        max_dist: np.ndarray | None = None,
        chunk: int = 250_000,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Renvoie `(hit [N] bool, t_hit [N] float64, face_idx [N] int64)`."""
        n = len(origins)
        hit = np.zeros(n, dtype=bool)
        t_hit = np.full(n, np.inf, dtype=np.float64)
        face_idx = np.full(n, -1, dtype=np.int64)
        if n == 0:
            return hit, t_hit, face_idx

        orig = np.asarray(origins, dtype=np.float64)
        dirs = normer(np.asarray(directions, dtype=np.float64))
        md = np.asarray(max_dist, dtype=np.float64) if max_dist is not None else None

        if self._embree is not None:
            for s0 in range(0, n, chunk):
                s1 = min(s0 + chunk, n)
                locs, idx_r, faces = self._embree.intersects_location(
                    orig[s0:s1], dirs[s0:s1], multiple_hits=False
                )
                if len(idx_r) == 0:
                    continue
                dists = np.linalg.norm(locs - orig[s0 + idx_r], axis=1)
                if md is not None:
                    keep = (dists > 1e-5) & (dists < md[s0 + idx_r])
                    idx_r = idx_r[keep]
                    dists = dists[keep]
                    faces = faces[keep]
                if len(idx_r) == 0:
                    continue
                g_idx = s0 + idx_r
                hit[g_idx] = True
                t_hit[g_idx] = dists
                face_idx[g_idx] = faces
            return hit, t_hit, face_idx

        t_g, f_g = self._gpu.first_hit(orig, dirs, max_dist=md)
        hit = f_g >= 0
        t_hit = t_g.astype(np.float64)
        face_idx = f_g
        return hit, t_hit, face_idx


def estimer_plateau(centres_cam: np.ndarray, vertices: np.ndarray) -> tuple[np.ndarray, float, np.ndarray]:
    """Estime l'axe vertical `u_up`, la cote `z_floor` et le centre du plateau tournant (100 % P8)."""
    c = np.asarray(centres_cam, dtype=np.float64)
    v = np.asarray(vertices, dtype=np.float64)
    obj_center = v.mean(axis=0)
    if len(c) >= 3:
        cc = c - c.mean(axis=0, keepdims=True)
        _, _, vt = np.linalg.svd(cc, full_matrices=False)
        u_up = vt[-1]
        if float(np.dot(c.mean(axis=0) - obj_center, u_up)) < 0.0:
            u_up = -u_up
    else:
        u_up = normer((c.mean(axis=0) - obj_center)[None, :])[0]
    u_up = normer(u_up[None, :])[0]
    z_floor = float(np.min(v @ u_up)) - 0.5
    return u_up, z_floor, obj_center


def ombre_plateau(
    points: np.ndarray,
    directions: np.ndarray,
    distances: np.ndarray,
    u_up: np.ndarray,
    z_floor: float,
    obj_center: np.ndarray,
    rayon_plateau_mm: float = 350.0,
) -> np.ndarray:
    """Detecte si un rayon `(point -> LED)` traverse le disque du plateau tournant avant d'atteindre la LED."""
    denom = directions @ u_up  # [N]
    z_p = points @ u_up
    descend = denom < -1e-6
    t = np.where(descend, (z_floor - z_p) / np.where(descend, denom, -1.0), -1.0)
    ok = descend & (t > 0.0) & (t < distances - MARGE_DIST_LED_MM)
    if not ok.any():
        return np.zeros(len(points), dtype=bool)
    p_hit = points[ok] + t[ok, None] * directions[ok]
    delta = p_hit - obj_center[None, :]
    delta_t = delta - (delta @ u_up)[:, None] * u_up[None, :]
    r2 = (delta_t * delta_t).sum(axis=1)
    out = np.zeros(len(points), dtype=bool)
    out[ok] = r2 <= (rayon_plateau_mm * rayon_plateau_mm)
    return out


def lisser_normales_aretes(
    mesh: Any,
    points: np.ndarray,
    n_geo: np.ndarray,
    rayon_mm: float = 0.25,
    cos_min: float = 0.85,
) -> np.ndarray:
    """Lisse les normales dans un rayon de `rayon_mm` en preservant les aretes vives (`cos >= cos_min`)."""
    arbre = cKDTree(mesh.triangles_center)
    voisins = arbre.query_ball_point(points, rayon_mm, workers=-1)
    nombre = np.fromiter(map(len, voisins), dtype=np.int64, count=len(voisins))
    if nombre.sum() == 0:
        return n_geo.copy()
    i = np.repeat(np.arange(len(points)), nombre)
    j = np.concatenate(voisins).astype(np.int64)
    nf = np.asarray(mesh.face_normals[j], dtype=np.float64)
    poids = np.asarray(mesh.area_faces[j], dtype=np.float64) * ((nf * n_geo[i]).sum(axis=1) >= cos_min)
    n_acc = np.zeros((len(points), 3), dtype=np.float64)
    np.add.at(n_acc, i, nf * poids[:, None])
    norme = np.linalg.norm(n_acc, axis=1, keepdims=True)
    bon = norme[:, 0] > 1e-12
    out = n_geo.copy()
    out[bon] = n_acc[bon] / norme[bon]
    return out


def _directions_hemisphere_cosinus(n_rays: int = 64) -> np.ndarray:
    """Echantillonnage deterministe de Fibonacci pondere cosinus sur l'hemisphere z > 0."""
    k = np.arange(n_rays, dtype=np.float64)
    u = (k + 0.5) / n_rays
    phi = 2.0 * math.pi * k / ((1.0 + math.sqrt(5.0)) / 2.0)
    r = np.sqrt(u)
    x = r * np.cos(phi)
    y = r * np.sin(phi)
    z = np.sqrt(np.maximum(1.0 - u, 1e-8))
    return np.stack([x, y, z], axis=1)


def _directions_cone_miroir() -> tuple[np.ndarray, np.ndarray]:
    """Directions locales autour de l'axe z (miroir) pour cones D->S etroit (0 & 4 deg) et large (12 deg)."""
    narrow = [[0.0, 0.0, 1.0]]
    th4 = math.radians(4.0)
    for k in range(8):
        phi = 2.0 * math.pi * k / 8.0
        narrow.append([math.sin(th4) * math.cos(phi), math.sin(th4) * math.sin(phi), math.cos(th4)])
    broad = []
    th12 = math.radians(12.0)
    for k in range(8):
        phi = 2.0 * math.pi * (k + 0.5) / 8.0
        broad.append([math.sin(th12) * math.cos(phi), math.sin(th12) * math.sin(phi), math.cos(th12)])
    return np.asarray(narrow, dtype=np.float64), np.asarray(broad, dtype=np.float64)


def _base_locale(vec: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    z = normer(vec)
    ref = np.where(np.abs(z[:, :1]) < 0.9, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
    x = normer(ref - (ref * z).sum(axis=1, keepdims=True) * z)
    y = np.cross(z, x)
    return x, y, z


def pretracer_transport_2rebonds(
    raycaster: MeshRaycaster,
    surfel_pts: np.ndarray,
    surfel_nrm: np.ndarray,
    surfel_rho0: np.ndarray,
    poses_R: np.ndarray,
    poses_C: np.ndarray,
    led_pos: np.ndarray,
    led_axe: np.ndarray,
    led_mu: np.ndarray,
    led_i0: np.ndarray,
    exclues_poses: np.ndarray,
    u_up: np.ndarray,
    z_floor: float,
    obj_center: np.ndarray,
    n_macro: int = 512,
    n_hemi: int = 64,
    graine: int = 0,
) -> dict[str, np.ndarray]:
    """Pre-trace le transport de cavite 2 rebonds (`D->D` et `D->S`) via 512 macro-facettes sur le maillage.

    Renvoie :
    - `ao [R]` : occlusion ambiante dans [0, 1] (`1.0` = convexe / ouvert, `< 1` = cavite).
    - `e_dd [R, V, M, 3]` : irradiance diffuse indirecte (2 rebonds radiosity) en unites de `E` (`I/E` scaling).
    - `e_ds_narrow [R, V, M, 3]` : radiance indirecte dans le cone miroir etroit (0-4 deg) -> `s07_bol` email.
    - `e_ds_broad [R, V, M, 3]` : radiance indirecte dans le cone miroir large (12 deg).
    """
    import trimesh

    n_surf = len(surfel_pts)
    n_v = len(poses_C)
    n_m = len(led_pos)
    mesh = raycaster.mesh

    # 1. Echantillonner `n_macro` macro-facettes uniformement sur toute la surface 3D du maillage
    pts_s, f_s = trimesh.sample.sample_surface(mesh, n_macro, seed=graine)[:2]
    macro_pts = np.asarray(pts_s, dtype=np.float64)
    macro_nrm = normer(np.asarray(mesh.face_normals[f_s], dtype=np.float64))
    arbre_macro = cKDTree(macro_pts)

    # Associer un albedo initial detache a chaque macro-facette depuis le surfel visible le plus proche
    fini_rho = np.isfinite(surfel_rho0).all(axis=1) & (surfel_rho0.mean(axis=1) > 1e-5)
    if fini_rho.any():
        rho_med = np.median(surfel_rho0[fini_rho], axis=0)
        arbre_surf = cKDTree(surfel_pts[fini_rho])
        dists_s, idx_s = arbre_surf.query(macro_pts, workers=-1)
        macro_rho = surfel_rho0[fini_rho][idx_s].copy()
        # Sur les faces arrieres eloignees non vues, utiliser la mediane d'objet
        macro_rho[dists_s > 15.0] = rho_med
    else:
        macro_rho = np.full((n_macro, 3), 0.1, dtype=np.float64)
    # Normaliser la reflectance diffuse macro en [0, 0.9] si deja en unites I/E (la radiosity reste homogene en unites I/E!)
    # Note : `surfel_rho0` est en unites `I / (E * nl) = (k * c_LED * rho_phys / pi)`.
    # Or en radiosity physique, le transfert de 1 rebond multiplie par `rho_phys / pi` (sans facteur k!).
    # Si `surfel_rho0` vaut ~`0.3 * k/pi` et que l'on divise par un facteur d'echelle estime `s_macro`,
    # on obtient `rho_phys` borne dans `[0, 0.85]` pour une serie de radiosity strictement convergente (< 1).
    q95_rho = float(np.quantile(macro_rho.max(axis=1), 0.95)) if len(macro_rho) else 1.0
    # Si q95_rho > 0.30, c'est en unites k*rho/pi (MARTINE ~0.5..1.5), sinon deja en rho/pi (~0.1..0.3)
    echelle_radiosity = min(1.0, 0.75 / max(math.pi * q95_rho, 1e-6))
    macro_albedo_phys = np.clip(math.pi * macro_rho * echelle_radiosity, 0.0, 0.85)  # [M_macro, 3]

    # 2. Irradiance directe sur les 512 macro-facettes pour chaque (vue v, LED m)
    e_macro = np.zeros((n_macro, n_v, n_m), dtype=np.float32)
    for v in range(n_v):
        sources = poses_C[v] + led_pos @ poses_R[v].T  # [M, 3]
        axes = led_axe @ poses_R[v].T  # [M, 3]
        l_vec = sources[None, :, :] - macro_pts[:, None, :]  # [Q, M, 3]
        d = np.linalg.norm(l_vec, axis=-1)
        l_dir = l_vec / np.maximum(d[..., None], 1e-9)
        nl = (l_dir * macro_nrm[:, None, :]).sum(axis=-1)
        cone = np.clip(-(l_dir * axes[None, :, :]).sum(axis=-1), 0.0, None) ** led_mu[None, :]
        E_raw = led_i0[None, :] * cone * np.maximum(nl, 0.0) / np.maximum(d * d, 1e-6)
        cand = (nl > 1e-3) & (~exclues_poses[v][None, :]) & (E_raw > 0)
        qi, mi = np.nonzero(cand)
        if len(qi):
            orig = macro_pts[qi] + DECALAGE_RAYON_MM * macro_nrm[qi]
            dirs = l_dir[qi, mi]
            dists = d[qi, mi]
            hit_m, _, _ = raycaster.first_hit(orig, dirs, max_dist=dists - MARGE_DIST_LED_MM)
            hit_p = ombre_plateau(orig, dirs, dists, u_up, z_floor, obj_center)
            vis = ~(hit_m | hit_p)
            e_macro[qi[vis], v, mi[vis]] = E_raw[qi[vis], mi[vis]].astype(np.float32)

    # 3. Matrice de facteurs de forme macro->macro (64 rayons cosinus par macro-facette)
    hemi_loc = _directions_hemisphere_cosinus(n_hemi)  # [H, 3]
    tx_m, ty_m, tz_m = _base_locale(macro_nrm)
    dirs_mm = (
        hemi_loc[None, :, 0:1] * tx_m[:, None, :]
        + hemi_loc[None, :, 1:2] * ty_m[:, None, :]
        + hemi_loc[None, :, 2:3] * tz_m[:, None, :]
    ).reshape(-1, 3)
    orig_mm = np.repeat(macro_pts + 0.1 * macro_nrm, n_hemi, axis=0)
    hit_mm, t_mm, _ = raycaster.first_hit(orig_mm, dirs_mm)
    F_mm = np.zeros((n_macro, n_macro), dtype=np.float32)
    if hit_mm.any():
        h_idx = np.flatnonzero(hit_mm)
        src_q = h_idx // n_hemi
        p_hit = orig_mm[h_idx] + t_mm[h_idx, None] * dirs_mm[h_idx]
        dst_q = arbre_macro.query(p_hit, workers=-1)[1]
        np.add.at(F_mm, (src_q, dst_q), 1.0 / float(n_hemi))

    # Radiosite 3 rebonds : L_macro[Q, V*M, 3] = radiosite sortante (en unites I_direct / (k * c_LED) = rho_phys/pi * E)
    # Note : on stocke `B_macro = (rho_phys) * E_tot`, donc l'irradiance diffuse recue par une facette i est
    # `E_DD = sum_q F_iq * B_macro_q` (sans facteur pi supplementaire car hemisphere pondere cosinus integre pi!).
    e_flat = e_macro.reshape(n_macro, n_v * n_m)  # [Q, T]
    alb = macro_albedo_phys.astype(np.float32)  # [Q, 3]
    B = e_flat[:, :, None] * alb[:, None, :]  # 1er rebond sortant [Q, T, 3]
    B_tot = B.copy()
    for _ in range(2):
        # F_mm @ B_c pour chaque canal c
        B_next = np.empty_like(B)
        for c in range(3):
            B_next[:, :, c] = (F_mm @ B[:, :, c]) * alb[:, c : c + 1]
        B_tot += B_next
        B = B_next

    # 4. Lancer hemispherique D->D depuis chaque surfel (64 rayons -> AO + e_DD)
    tx_s, ty_s, tz_s = _base_locale(surfel_nrm)
    dirs_sd = (
        hemi_loc[None, :, 0:1] * tx_s[:, None, :]
        + hemi_loc[None, :, 1:2] * ty_s[:, None, :]
        + hemi_loc[None, :, 2:3] * tz_s[:, None, :]
    ).reshape(-1, 3)
    orig_sd = np.repeat(surfel_pts + 0.1 * surfel_nrm, n_hemi, axis=0)
    hit_sd, t_sd, _ = raycaster.first_hit(orig_sd, dirs_sd)

    ao = np.ones(n_surf, dtype=np.float32)
    e_dd = np.zeros((n_surf, n_v * n_m, 3), dtype=np.float32)
    if hit_sd.any():
        h_idx = np.flatnonzero(hit_sd)
        src_i = h_idx // n_hemi
        hits_per_surf = np.bincount(src_i, minlength=n_surf)
        ao = (1.0 - hits_per_surf / float(n_hemi)).astype(np.float32)
        p_hit = orig_sd[h_idx] + t_sd[h_idx, None] * dirs_sd[h_idx]
        dst_q = arbre_macro.query(p_hit, workers=-1)[1]
        # Accumuler par paquets creux sur les surfels reellement concaves (ao < 0.99)
        from scipy.sparse import coo_matrix

        F_sm = coo_matrix(
            (np.full(len(src_i), 1.0 / float(n_hemi), dtype=np.float32), (src_i, dst_q)),
            shape=(n_surf, n_macro),
        ).tocsr()
        for c in range(3):
            e_dd[:, :, c] = F_sm @ B_tot[:, :, c]

    # 5. Cones miroir D->S par vue pour les surfels potentiellement concaves (ao < 0.985)
    e_ds_narrow = np.zeros((n_surf, n_v, n_m, 3), dtype=np.float32)
    e_ds_broad = np.zeros((n_surf, n_v, n_m, 3), dtype=np.float32)
    concaves = np.flatnonzero(ao < 0.985)
    if len(concaves) > 0:
        cone_n, cone_b = _directions_cone_miroir()
        B_vm = (B_tot / math.pi).reshape(n_macro, n_v, n_m, 3)  # radiance sortante L = B / pi
        pts_c = surfel_pts[concaves]
        nrm_c = surfel_nrm[concaves]
        for v in range(n_v):
            v_dir = normer(poses_C[v][None, :] - pts_c)
            nv = (nrm_c * v_dir).sum(axis=1)
            front = nv > 0.05
            if not front.any():
                continue
            ci = concaves[front]
            pc = pts_c[front]
            nc = nrm_c[front]
            vc = v_dir[front]
            r0 = normer(2.0 * (nc * vc).sum(axis=1, keepdims=True) * nc - vc)
            rx, ry, rz = _base_locale(r0)
            for cone_loc, target in ((cone_n, e_ds_narrow), (cone_b, e_ds_broad)):
                k_c = len(cone_loc)
                dirs_c = (
                    cone_loc[None, :, 0:1] * rx[:, None, :]
                    + cone_loc[None, :, 1:2] * ry[:, None, :]
                    + cone_loc[None, :, 2:3] * rz[:, None, :]
                ).reshape(-1, 3)
                orig_c = np.repeat(pc + 0.1 * nc, k_c, axis=0)
                hit_c, t_c, _ = raycaster.first_hit(orig_c, dirs_c)
                if not hit_c.any():
                    continue
                hc = np.flatnonzero(hit_c)
                s_loc = hc // k_c
                p_hit = orig_c[hc] + t_c[hc, None] * dirs_c[hc]
                dst_q = arbre_macro.query(p_hit, workers=-1)[1]
                # Contribution moyenne par rayon du cone (en unites de radiance reflectee L_in)
                contrib = B_vm[dst_q, v, :, :] / float(k_c)  # [Nh, M, 3]
                np.add.at(target, (ci[s_loc], v), contrib)

    return {
        "ao": ao,
        "e_dd": e_dd.reshape(n_surf, n_v, n_m, 3),
        "e_ds_narrow": e_ds_narrow,
        "e_ds_broad": e_ds_broad,
    }
