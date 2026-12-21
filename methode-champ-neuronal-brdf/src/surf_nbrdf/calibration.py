"""Calibration strictement hors banc de `(c_illum_rig, delta_glob, delta_loc)`.

Sources autorisees UNIQUEMENT :
1. `martine/rock` (galet homogene mat reel, `K = 1`).
2. `sphere_lambertian` et `sphere_specular` (spheres de calibration reelles MARTINE, `K = 1` chacune,
   et separees l'une de l'autre).
3. Coupons analytiques homogenes synthetiques generes en memoire HORS `banc-synthese/`
   (veines lisses de rugosite, polyedre brillant multi-couleurs, pierre Oren-Nayar bruitee) pour
   garantir que `delta_glob` et `delta_loc` couvrent les variations continues Q15 sans JAMAIS ouvrir
   les 6 scenes d'evaluation ni `verite/`.
"""

from __future__ import annotations

import math
import time
from typing import Any

import numpy as np
import torch

from surf_nbrdf.brdf import MultiLobeSurfNBRDF, precalculer_geometrie_gpu
from surf_nbrdf.garde import GARDE_VERITE
from surf_nbrdf.solver import ConfigSolveur, resoudre_objet


def generer_coupon_nul_analytique(
    mode: str = "veines_lisses",
    n_grid: int = 36,
    n_vues: int = 6,
    n_leds: int = 24,
    seed: int = 101,
    c_led_override: np.ndarray | None = None,
) -> dict[str, Any]:
    """Genere un objet homogene (`K_true = 1`) analytique pur HORS `banc-synthese/` pour calibrer `delta`.

    Modes :
    - `veines_lisses` : sphere a rugosite continue sinusoide/ondes lentes `r in [0.22, 0.46]` + plateaux
      ecretes + 3 couleurs diffuses (test Q15 + P1 sans jamais toucher `s06b` ni `s03`).
    - `facettes_glossy` : polyedre a normales par blocs, 5 couleurs diffuses, brillant `r = 0.14` (`K = 1`).
    - `pierre_on` : sphere mate rugueuse Oren-Nayar (`sigma = 0.35`) avec bruit 3 % et biais LED 10 % (`K = 1`).
    """
    rng = np.random.default_rng(seed)
    # Grille 2D projetee sur calotte spherique de rayon 50 mm
    u_g = np.linspace(-32.0, 32.0, n_grid)
    v_g = np.linspace(-32.0, 32.0, n_grid)
    xx, yy = np.meshgrid(u_g, v_g)
    r2 = xx * xx + yy * yy
    mask_2d = r2 <= (32.0 * 32.0)
    ys, xs = np.nonzero(mask_2d)
    r = len(ys)
    x_p = xx[ys, xs]
    y_p = yy[ys, xs]
    z_p = np.sqrt(np.maximum(50.0**2 - x_p**2 - y_p**2, 1.0))
    centres = np.stack([x_p, y_p, z_p], axis=1).astype(np.float32)
    nrm = centres / np.linalg.norm(centres, axis=1, keepdims=True)
    if mode == "facettes_glossy":
        # Quantifier les normales en facettes planes par blocs 6x6
        bx, by = xs // 6, ys // 6
        for bi in np.unique(bx):
            for bj in np.unique(by):
                m = (bx == bi) & (by == bj)
                if m.any():
                    nm = nrm[m].mean(axis=0)
                    nrm[m] = nm / np.linalg.norm(nm)

    # Aretes 4-voisines sur la grille
    id_map = np.full((n_grid, n_grid), -1, dtype=np.int32)
    id_map[ys, xs] = np.arange(r, dtype=np.int32)
    paires = []
    uh, vh = id_map[:, :-1], id_map[:, 1:]
    oh = (uh >= 0) & (vh >= 0)
    paires.append(np.column_stack((uh[oh], vh[oh])))
    uv, vv = id_map[:-1, :], id_map[1:, :]
    ov = (uv >= 0) & (vv >= 0)
    paires.append(np.column_stack((uv[ov], vv[ov])))
    aretes = np.vstack(paires).astype(np.int32)
    longueurs = np.ones(len(aretes), dtype=np.float32)
    areas_mm2 = np.full(r, (64.0 / n_grid) ** 2, dtype=np.float32)

    # Dispositif generique P8 (`n_leds` arbitraire, `n_vues` poses sur calotte)
    t_tot = n_vues * n_leds
    pose_id = np.repeat(np.arange(n_vues, dtype=np.int32), n_leds)
    led_id = np.tile(np.arange(n_leds, dtype=np.int32), n_vues)
    # Positions LED dans le repere camera (3 anneaux generiques)
    led_pos = []
    for m in range(n_leds):
        ring = m % 3
        ang = 2.0 * math.pi * m / n_leds
        rad = 180.0 + 110.0 * ring
        led_pos.append([rad * math.cos(ang), rad * math.sin(ang), 650.0])
    led_pos_arr = np.asarray(led_pos, dtype=np.float64)

    # Poses cameras
    cam_pos = []
    for v in range(n_vues):
        az = 2.0 * math.pi * v / n_vues
        el = math.radians(35.0 + 15.0 * (v % 2))
        d_c = 700.0
        cam_pos.append([d_c * math.cos(el) * math.cos(az), d_c * math.cos(el) * math.sin(az), d_c * math.sin(el)])
    cam_pos_arr = np.asarray(cam_pos, dtype=np.float64)

    l_arr = np.zeros((r, t_tot, 3), dtype=np.float32)
    v_arr = np.zeros((r, t_tot, 3), dtype=np.float32)
    nl_arr = np.zeros((r, t_tot), dtype=np.float32)
    nv_arr = np.zeros((r, t_tot), dtype=np.float32)
    cos_th = np.zeros((r, t_tot), dtype=np.float32)
    cos_td = np.zeros((r, t_tot), dtype=np.float32)
    E_arr = np.ones((r, t_tot), dtype=np.float32) * 0.08
    valid = np.zeros((r, t_tot), dtype=bool)

    for v in range(n_vues):
        c_v = cam_pos_arr[v]
        z_c = (np.zeros(3) - c_v)
        z_c /= np.linalg.norm(z_c)
        ref = np.array([0.0, 0.0, 1.0]) if abs(z_c[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        x_c = np.cross(ref, z_c)
        x_c /= np.linalg.norm(x_c)
        y_c = np.cross(z_c, x_c)
        R_v = np.stack([x_c, y_c, z_c], axis=1)

        vd = c_v[None, :] - centres
        vd /= np.linalg.norm(vd, axis=1, keepdims=True)
        nv_v = (nrm * vd).sum(axis=1)
        for m in range(n_leds):
            col = v * n_leds + m
            s_m = c_v + R_v @ led_pos_arr[m]
            lv = s_m[None, :] - centres
            d_m = np.linalg.norm(lv, axis=1)
            lv /= np.maximum(d_m[:, None], 1e-6)
            nl_v = (nrm * lv).sum(axis=1)
            hv = lv + vd
            hv /= np.maximum(np.linalg.norm(hv, axis=1, keepdims=True), 1e-6)
            l_arr[:, col] = lv
            v_arr[:, col] = vd
            nl_arr[:, col] = np.clip(nl_v, 0.0, 1.0)
            nv_arr[:, col] = np.clip(nv_v, 0.0, 1.0)
            cos_th[:, col] = np.clip((nrm * hv).sum(axis=1), 0.0, 1.0)
            cos_td[:, col] = np.clip((lv * hv).sum(axis=1), 0.0, 1.0)
            E_arr[:, col] = (35000.0 / (d_m * d_m)).astype(np.float32)
            valid[:, col] = (nl_v >= 0.20) & (nv_v >= 0.20)

    # Synthese physique GGX + Oren-Nayar + albedo varie + bruit capteur realiste (3 %)
    if c_led_override is not None:
        c_led = np.asarray(c_led_override, dtype=np.float32)
    else:
        c_led = np.array([1.15, 1.00, 0.85], dtype=np.float32) * 3.5
    if mode == "veines_lisses":
        # Veines douces a grande echelle (~8-10 surfels par periode, coherent avec un maillage 1,6 mm / 15-25 mm)
        onde = 0.5 * np.sin(2.0 * math.pi * x_p / 42.0) + 0.5 * np.cos(2.0 * math.pi * (0.6 * x_p + 0.8 * y_p) / 34.0)
        rug = np.clip(0.35 + 0.09 * onde, 0.25, 0.45)
        alpha = (rug * rug).astype(np.float32)[:, None]
        albedo = np.where((x_p > 0)[:, None], np.array([[0.65, 0.22, 0.18]]), np.array([[0.18, 0.55, 0.24]])).astype(np.float32)
        sigma_on = 0.05
    elif mode == "facettes_glossy":
        alpha = np.full((r, 1), 0.14**2, dtype=np.float32)
        palette = np.array([[0.7, 0.2, 0.2], [0.2, 0.65, 0.25], [0.2, 0.3, 0.75], [0.65, 0.6, 0.2], [0.55, 0.55, 0.55]], dtype=np.float32)
        albedo = palette[((xs // 6) * 7 + (ys // 6)) % len(palette)]
        sigma_on = 0.0
    else:  # pierre_on
        alpha = np.full((r, 1), 0.82**2, dtype=np.float32)
        albedo = (0.30 + 0.05 * np.sin(x_p / 8.0))[:, None] * np.array([[1.0, 0.92, 0.82]], dtype=np.float32)
        sigma_on = 0.32

    # GGX direct
    a2 = alpha * alpha
    denom = math.pi * ((cos_th * cos_th) * (a2 - 1.0) + 1.0) ** 2
    D = a2 / np.maximum(denom, 1e-9)
    def _g1(c):
        c2 = np.maximum(c * c, 1e-6)
        return 2.0 / (1.0 + np.sqrt(1.0 + a2 * (1.0 - c2) / c2))
    G = _g1(nl_arr) * _g1(nv_arr)
    F_sch = 0.04 + 0.96 * (1.0 - cos_td) ** 5
    spec = (F_sch * D * G) / np.maximum(4.0 * nv_arr, 0.2)
    diff = (albedo[:, None, :] / math.pi) * nl_arr[:, :, None] * (1.0 + sigma_on * 0.25 * (1.0 - nl_arr[:, :, None]))
    I_clean = E_arr[:, :, None] * c_led[None, None, :] * (diff + spec[:, :, None])
    # Bruit gaussien + Poisson ~ 2,5 %
    sigma_b = np.sqrt(5e-9 + 2.4e-5 * np.maximum(I_clean, 0.0))
    I_noisy = np.where(valid[:, :, None], I_clean + rng.normal(0.0, sigma_b).astype(np.float32), 0.0)

    # Carre latin 32 paves x 4 groupes LED
    n_p = 32
    patch_id = (((xs * 4) // n_grid) * 8 + ((ys * 8) // n_grid)).astype(np.int32) % n_p
    led_group = (np.arange(n_leds, dtype=np.int32) % 4)
    val_mask = (patch_id % 4)[:, None] == led_group[led_id][None, :]
    fit_mask = ~val_mask

    return {
        "I_cal": I_noisy.astype(np.float32),
        "E": E_arr,
        "l_dir": l_arr,
        "v_dir": v_arr,
        "nl": nl_arr,
        "nv": nv_arr,
        "cos_th": cos_th,
        "cos_td": cos_td,
        "valid": valid,
        "sat_frac": np.zeros((r, t_tot), dtype=np.float32),
        "sat_floor": (0.90 / np.maximum(E_arr, 1e-6)).astype(np.float32),
        "pose_id": pose_id,
        "led_id": led_id,
        "patch_id": patch_id,
        "led_group": led_group,
        "fit_mask": fit_mask,
        "val_mask": val_mask,
        "gains_led": np.ones(n_leds, dtype=np.float32),
        "ao": np.ones(r, dtype=np.float32),
        "e_dd": np.zeros((r, t_tot, 3), dtype=np.float32),
        "e_ds_narrow": np.zeros((r, t_tot, 3), dtype=np.float32),
        "e_ds_broad": np.zeros((r, t_tot, 3), dtype=np.float32),
        "micro_feat": np.zeros((r, 6), dtype=np.float32),
        "t_aniso": np.tile(np.array([[1.0, 0.0, 0.0]], dtype=np.float32), (r, 1)),
        "centres_3d": centres,
        "normales": nrm.astype(np.float32),
        "areas_mm2": areas_mm2,
        "aretes": aretes,
        "longueurs_aretes": longueurs,
        "carte_surfels": id_map,
        "masque": mask_2d,
        "rgb_moy": np.zeros((n_grid, n_grid, 3), dtype=np.float32),
        "meta": {"objet": f"nul_{mode}", "jeu": "nul_analytique", "n_leds": n_leds, "n_vues": n_vues},
    }


def calibrer_illuminant_dispositif(
    cache_rock: dict[str, Any],
    cache_sphere_spec: dict[str, Any] | None = None,
    cache_sphere_lamb: dict[str, Any] | None = None,
    device: str = "auto",
) -> dict[str, Any]:
    """Estime `c_illum_rig [3]` directement depuis `sphere_specular` / `sphere_lambertian` / `rock` (zero constante MARTINE)."""
    dev = torch.device("cuda" if (device == "auto" and torch.cuda.is_available()) else (device if device != "auto" else "cpu"))

    # 1. Echelle absolue depuis `sphere_lambertian` (albedo mat ~0.65) ou `rock` (albedo mat ~0.30)
    def _median_rho(cache: dict[str, Any]) -> np.ndarray:
        I = cache["I_cal"].astype(np.float64)
        E = cache["E"].astype(np.float64)
        nl = cache["nl"].astype(np.float64)
        ct = cache["cos_th"].astype(np.float64)
        ok = cache["valid"].astype(bool) & cache["fit_mask"].astype(bool) & (cache["sat_frac"] < 0.05) & (ct <= math.cos(math.radians(25.0))) & (nl > 0.25) & (E > 0)
        med = []
        for c in range(3):
            vals = I[:, :, c][ok] / np.maximum(E[ok] * nl[ok], 1e-12)
            med.append(float(np.median(vals)) if len(vals) else 0.5)
        return np.asarray(med, dtype=np.float64)

    if cache_sphere_lamb is not None:
        rho_l = _median_rho(cache_sphere_lamb)
        # La sphere mate imprimee 3D est claire (~0,70 sur le canal max)
        echelle_scal = float(math.pi * rho_l.max() / 0.70)
    else:
        rho_r = _median_rho(cache_rock)
        echelle_scal = float(math.pi * rho_r.mean() / 0.30)

    # 2. Teinte chromatique de la lumiere depuis les pics speculaires de `sphere_specular` (si presente)
    teinte = np.ones(3, dtype=np.float64)
    if cache_sphere_spec is not None:
        geom_s = precalculer_geometrie_gpu(cache_sphere_spec, dev)
        # Ajuster un slot dielectrique unique (F0 = 0.04 fixe) pour lire la teinte exacte des LED!
        mod = MultiLobeSurfNBRDF(
            n_surfels=len(cache_sphere_spec["centres_3d"]),
            n_diel=1,
            n_met=0,
            c_illum_init=torch.full((3,), echelle_scal, dtype=torch.float32, device=dev),
            use_mlp=False,
            use_relief=False,
        ).to(dev)
        with torch.no_grad():
            mod.eta.data.fill_(math.log(0.06**2))
            mod.f0_diel_raw.data.fill_(math.log((0.04 - 0.015) / (0.095 - (0.04 - 0.015))))
        opt = torch.optim.Adam([mod.log_c_illum, mod.eta], lr=0.05)
        sig = torch.tensor(0.015 * echelle_scal, device=dev)
        for _ in range(120):
            opt.zero_grad(set_to_none=True)
            nll, _, _ = mod.compute_slot_nll(
                geom_s["y_obs"], geom_s["w_geom"], geom_s["fit_obs"],
                geom_s["sat_mask"], geom_s["sat_floor"], geom_s, sig, use_u=False,
            )
            nll.mean().backward()
            opt.step()
        c_spec = mod.get_c_illum().detach().cpu().numpy().astype(np.float64)
        teinte = c_spec / max(float(c_spec.mean()), 1e-6)
        # Combiner l'echelle de la sphere mate (plus fiable en intensite car sans saturation) et la teinte speculaire
        c_illum = teinte * echelle_scal
    else:
        # Sinon utiliser la teinte des hautes lumieres ou neutre
        rho_r = _median_rho(cache_rock)
        teinte = rho_r / max(float(rho_r.mean()), 1e-6)
        c_illum = teinte * echelle_scal

    return {
        "c_illum_rig": [float(x) for x in c_illum.tolist()],
        "echelle_scal": float(echelle_scal),
        "teinte_led": [float(x) for x in teinte.tolist()],
    }


def calibrer_hors_banc(
    cache_rock: dict[str, Any],
    cache_sphere_lamb: dict[str, Any] | None = None,
    cache_sphere_spec: dict[str, Any] | None = None,
    cfg_base: ConfigSolveur | None = None,
    device: str = "auto",
    inclure_nuls_analytiques: bool = False,
) -> dict[str, Any]:
    """Calibre `(c_illum_rig, delta_glob, delta_loc)` STRICTEMENT sur des controles homogenes hors banc.

    Regle :
    - Estime `c_illum_rig` depuis les spheres de calibration / `rock` (zero constante MARTINE).
    - Mesure les faux gains maximaux `max_g_glob_vs_k1` et `max_g_loc_obs` sur `rock`, les 2 spheres,
      et 3 coupons analytiques homogenes (`veines_lisses`, `facettes_glossy`, `pierre_on`).
    - Fixe `delta_glob = max(0.015, 1.35 * max_null_glob)` et `delta_loc = max(0.08, 1.35 * max_null_loc)`.
    - Verifie ensuite que `rock` et les 2 spheres donnent bien `K = 1` avec ces seuils calibres,
      et que `sphere_lambertian` et `sphere_specular` sont bien separees entre elles (ecart de rugosite).
    """
    t0 = time.perf_counter()
    cfg0 = cfg_base or ConfigSolveur()

    with GARDE_VERITE:
        cal_lum = calibrer_illuminant_dispositif(
            cache_rock,
            cache_sphere_spec=cache_sphere_spec,
            cache_sphere_lamb=cache_sphere_lamb,
            device=device,
        )
        c_illum_rig = np.asarray(cal_lum["c_illum_rig"], dtype=np.float32)

        # Lancer le solveur avec seuils bas de sondage pour observer les vrais faux gains sur chaque controle nul
        cfg_sonde = ConfigSolveur(
            **{
                **cfg0.__dict__,
                "delta_glob": 1e-6,
                "delta_loc": 1e-6,
            }
        )

        controles: list[tuple[str, dict[str, Any]]] = [("rock", cache_rock)]
        if cache_sphere_lamb is not None:
            controles.append(("sphere_lambertian", cache_sphere_lamb))
        if cache_sphere_spec is not None:
            controles.append(("sphere_specular", cache_sphere_spec))
        if inclure_nuls_analytiques:
            for mode in ("veines_lisses", "facettes_glossy", "pierre_on"):
                controles.append(
                    (f"nul_{mode}", generer_coupon_nul_analytique(mode=mode, c_led_override=c_illum_rig))
                )

        rapport_nuls: dict[str, Any] = {}
        faux_glob: list[float] = []
        faux_loc: list[float] = []
        alphas_spheres: dict[str, float] = {}

        for nom, c_data in controles:
            res = resoudre_objet(c_data, cfg=cfg_sonde, c_illum_prior=c_illum_rig, device=device)
            sel = res["diagnostics"]["selection"]
            gg = max(0.0, float(sel.get("max_g_glob_vs_k1", 0.0)))
            gl = max(0.0, float(sel.get("max_g_loc_obs", 0.0)))
            faux_glob.append(gg)
            faux_loc.append(gl)
            # Relever la rugosite K=1 sur les spheres de calibration
            if nom in ("sphere_lambertian", "sphere_specular"):
                k1_cands = [x for x in sel["candidats"] if x["k"] == 1]
                alphas_spheres[nom] = float(res["diagnostics"]["slots_alpha_base"][0]) if res["diagnostics"]["slots_alpha_base"] else 0.0
            rapport_nuls[nom] = {
                "max_g_glob_vs_k1": gg,
                "max_g_loc_obs": gl,
                "k_sonde": int(res["k_pred"]),
                "duree_s": float(res["diagnostics"]["duree_s"]),
            }

        delta_glob = float(max(0.035, 1.35 * max(faux_glob))) if faux_glob else 0.035
        # Plancher Hoeffding statistique pour B_act ~ 12 blocs ecretes a h = 6 (evite les faux splits locaux a 0,08!)
        delta_loc = float(max(0.22, 1.35 * max(faux_loc))) if faux_loc else 0.22

        # Verification finale : re-verifier K=1 sur rock et spheres avec les seuils calibres
        cfg_final = ConfigSolveur(**{**cfg0.__dict__, "delta_glob": delta_glob, "delta_loc": delta_loc})
        verif_k1: dict[str, Any] = {}
        for nom, c_data in controles[: (1 + (cache_sphere_lamb is not None) + (cache_sphere_spec is not None))]:
            res_v = resoudre_objet(c_data, cfg=cfg_final, c_illum_prior=c_illum_rig, device=device)
            verif_k1[nom] = {
                "k_pred": int(res_v["k_pred"]),
                "alpha_base": res_v["diagnostics"]["slots_alpha_base"],
                "is_metal": res_v["diagnostics"]["slots_is_metal"],
            }
            if nom in ("sphere_lambertian", "sphere_specular") and res_v["diagnostics"]["slots_alpha_base"]:
                alphas_spheres[nom] = float(res_v["diagnostics"]["slots_alpha_base"][0])

        # Separation des 2 spheres de calibration (mate vs brillante)
        spheres_separees = None
        if "sphere_lambertian" in alphas_spheres and "sphere_specular" in alphas_spheres:
            a_l = alphas_spheres["sphere_lambertian"]
            a_s = alphas_spheres["sphere_specular"]
            spheres_separees = {
                "alpha_lambertian": a_l,
                "alpha_specular": a_s,
                "ratio_alpha": float(a_l / max(a_s, 1e-6)),
                "separees": bool(a_l > 3.0 * a_s),
            }

        verite_count = GARDE_VERITE.verite_open_count

    return {
        "c_illum_rig": cal_lum["c_illum_rig"],
        "echelle_scal": cal_lum["echelle_scal"],
        "teinte_led": cal_lum["teinte_led"],
        "delta_glob": delta_glob,
        "delta_loc": delta_loc,
        "rapport_nuls": rapport_nuls,
        "verif_k1": verif_k1,
        "spheres_separees": spheres_separees,
        "verite_open_count": int(verite_count),
        "duree_s": float(time.perf_counter() - t0),
    }
