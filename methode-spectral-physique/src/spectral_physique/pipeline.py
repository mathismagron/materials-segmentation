"""Orchestration bout en bout sous GARDE_VERITE (`verite_open_count == 0`).

Connecte proprement `io_scene.py`, `decoupage.py`, `descripteurs.py`, `calibration.py`
et `solveur.py` en streaming memoire faible (libere chaque pile EXR apres projection),
y compris pour `V=8` sur `d4` (`s09` 8M faces, `s10` 19M faces).
"""

from __future__ import annotations

import gc
import os
from pathlib import Path
import time
from typing import Any

import numpy as np

from spectral_physique.calibration import (
    ParametresCalibration,
    calibrer_hors_banc,
    calibrer_par_defaut,
    charger_calibration,
    verifier_scene_calibration,
)
from spectral_physique.descripteurs import (
    ConfigDescripteurs,
    ObservationVue,
    accumuler_depuis_tab_pose,
    calculer_descripteurs_regions,
    charger_cache_descripteurs,
    creer_accumulateurs_descripteurs,
    finaliser_descripteurs_regions,
    sauvegarder_cache_descripteurs,
)
from spectral_physique.garde import GARDE_VERITE, verifier_scene_autorisee
from spectral_physique.solveur import resoudre_segmentation
from spectral_physique.types import (
    ConfigDecoupage,
    ConfigSolveur,
    DescripteursRegions,
    ResultatDecoupage,
    ResultatSegmentation,
)


def segmenter_depuis_regions(
    decoupage: ResultatDecoupage,
    descripteurs: DescripteursRegions,
    config_solveur: ConfigSolveur | dict[str, Any] | None = None,
    calibration: ParametresCalibration | None = None,
    regime_v1: bool | None = None,
) -> ResultatSegmentation:
    """Segmente a partir des contrats `ResultatDecoupage` et `DescripteursRegions`."""
    cal = calibration if calibration is not None else calibrer_par_defaut()
    cfg_in: ConfigSolveur | None
    extra_override: dict[str, Any] = {}
    if isinstance(config_solveur, dict):
        cfg_in = None
        extra_override = dict(config_solveur)
    else:
        cfg_in = config_solveur
    cfg = cal.vers_config_solveur(cfg_in)
    if regime_v1 is not None or extra_override:
        extra_eff = dict(cfg.extra)
        extra_eff.update(extra_override)
        poids_rel_eff = 0.0 if not bool(extra_eff.get("activer_relief", True)) else cfg.poids_relief
        cfg = ConfigSolveur(
            poids_speculaire=cfg.poids_speculaire,
            poids_chroma_metal=cfg.poids_chroma_metal,
            poids_relief=poids_rel_eff,
            tau_homogeneite=cfg.tau_homogeneite,
            tau_fusion=cfg.tau_fusion,
            tau_barriere=cfg.tau_barriere,
            k_non_local=cfg.k_non_local,
            penalite_mdl=cfg.penalite_mdl,
            k_max=cfg.k_max,
            regime_v1=cfg.regime_v1 if regime_v1 is None else regime_v1,
            extra=extra_eff,
        )
    res = resoudre_segmentation(decoupage, descripteurs, cfg)
    if res.masque.any():
        labels_m = res.carte_labels[res.masque]
        if not np.all((labels_m >= 1) & (labels_m <= max(res.k_pred, 1))):
            raise RuntimeError("Violation Q16 : des pixels du masque n'ont pas d'etiquette dans 1..K")
    return res


def segmenter_depuis_observations(
    observations: ObservationVue | list[ObservationVue],
    decoupage: ResultatDecoupage,
    config_descripteurs: ConfigDescripteurs | None = None,
    config_solveur: ConfigSolveur | None = None,
    calibration: ParametresCalibration | None = None,
    regime_v1: bool | None = None,
    cache_descripteurs: str | Path | None = None,
) -> tuple[DescripteursRegions, ResultatSegmentation]:
    """Enchaine extraction des descripteurs unifies et resolution du clustering spectral."""
    cal = calibration if calibration is not None else calibrer_par_defaut()
    cfg_desc = cal.vers_config_descripteurs(config_descripteurs)

    if cache_descripteurs is not None and Path(cache_descripteurs).is_file():
        desc = charger_cache_descripteurs(cache_descripteurs)
    else:
        desc = calculer_descripteurs_regions(observations, decoupage, cfg_desc)
        if cache_descripteurs is not None:
            sauvegarder_cache_descripteurs(cache_descripteurs, desc)

    res = segmenter_depuis_regions(
        decoupage=decoupage,
        descripteurs=desc,
        config_solveur=config_solveur,
        calibration=cal,
        regime_v1=regime_v1,
    )
    return desc, res


def _parser_facteur_reduction(tier: str | None) -> int:
    if not tier:
        return 4
    t = str(tier).lower().strip()
    if t.startswith("d") and t[1:].isdigit():
        return max(1, int(t[1:]))
    return 4


def _normaliser_calibration(
    calibration: ParametresCalibration | dict[str, Any] | str | Path | None,
) -> ParametresCalibration:
    if calibration is None:
        return calibrer_par_defaut()
    if isinstance(calibration, ParametresCalibration):
        return calibration
    if isinstance(calibration, (str, Path)):
        return charger_calibration(calibration)
    d = dict(calibration)
    if "plancher_bandes_relief" in d:
        d["plancher_bandes_relief"] = tuple(float(x) for x in d["plancher_bandes_relief"])
    if "c_illum_rig" in d:
        ci = d["c_illum_rig"]
        d["c_illum_rig"] = (float(ci[0]), float(ci[1]), float(ci[2]))
    if "scenes_utilisees" in d:
        d["scenes_utilisees"] = tuple(str(x) for x in d["scenes_utilisees"])
    return ParametresCalibration(**d)


def _charger_scene_data(
    jeu: str | None,
    objet: str,
    tier: str | None = None,
    *,
    root: Path | None = None,
) -> Any:
    """Charge un `SceneData` ou `SceneSphereData` via `io_scene` en verifiant les objets fermes."""
    from spectral_physique import io_scene

    verifier_scene_autorisee(objet)
    jeu_l = str(jeu or "").lower().strip()
    obj_l = str(objet).lower().strip()

    est_sphere = (
        jeu_l in ("sphere", "spheres", "calibration", "martine_spheres")
        or obj_l in ("lambertian", "specular", "sphere_lambertian", "sphere_specular")
    )
    if est_sphere:
        cas = obj_l.replace("sphere_", "")
        fr = _parser_facteur_reduction(tier)
        return io_scene.charger_sphere_calibration(cas, facteur_reduction=fr, root=root)

    jeu_eff: str | None
    if jeu_l in ("synthetic", "synthetic-cluster", "martine"):
        jeu_eff = jeu_l
    elif jeu_l in ("reel", "real"):
        jeu_eff = "martine"
    else:
        jeu_eff = None

    return io_scene.charger_scene(objet, tier=tier, jeu=jeu_eff, root=root)


def extraire_decoupage_et_descripteurs_scene_data(
    scene: Any,
    *,
    pose_cible: int = 0,
    n_vues: int = 8,
    poses: list[int] | None = None,
    mode_exr_v1: str | None = None,
    graine_exr_v1: int = 2026,
    config_decoupage: ConfigDecoupage | None = None,
    config_descripteurs: ConfigDescripteurs | None = None,
    verifier_ombres: bool = True,
) -> tuple[ResultatDecoupage, DescripteursRegions, list[int]]:
    """Execute `decouper_scene` puis l'adaptateur multi-vues en streaming faible RAM.

    Reutilise `geom["tab_pose_cible"]` pour la pose cible et libere chaque pile EXR secondaire
    immediatement apres `io_scene.mesures_pose_depuis_pile` (indispensable sur `s09`/`s10` d4).
    """
    from spectral_physique import decoupage as mod_dec
    from spectral_physique import io_scene

    verifier_scene_autorisee(getattr(scene, "objet", ""))
    cfg_dec = config_decoupage if config_decoupage is not None else ConfigDecoupage()
    cfg_desc = config_descripteurs if config_descripteurs is not None else ConfigDescripteurs()

    if poses is None:
        poses_eff = io_scene.selectionner_poses(scene, pose_cible=int(pose_cible), n_vues=max(1, int(n_vues)))
    else:
        poses_eff = [int(p) for p in poses]
        if int(pose_cible) in poses_eff and poses_eff[0] != int(pose_cible):
            poses_eff = [int(pose_cible)] + [p for p in poses_eff if p != int(pose_cible)]

    pose_c = int(poses_eff[0])
    recol_delta_rel: float | None = 0.0 if mode_exr_v1 is None else None
    if mode_exr_v1 is not None:
        pile_o, m_o, _ = io_scene.charger_pile_exr(scene, pose_c, soustraire_noir=True, mode_exr_v1=None)
        pile_r, _, _ = io_scene.charger_pile_exr(
            scene, pose_c, soustraire_noir=True, mode_exr_v1=mode_exr_v1, graine_exr_v1=graine_exr_v1
        )
        m_b = np.asarray(m_o, dtype=bool)
        if m_b.any():
            po = np.asarray(pile_o[:, m_b, :], dtype=np.float64)
            pr = np.asarray(pile_r[:, m_b, :], dtype=np.float64)
            denom = float(np.linalg.norm(po))
            recol_delta_rel = float(np.linalg.norm(pr - po) / max(denom, 1e-12))
        else:
            recol_delta_rel = 0.0
        del pile_o, pile_r, m_o

    # 1) Decoupage invariant exr_v1 + lancer embreex + mesures de la pose cible
    t_et0 = time.perf_counter()
    dec, geom = mod_dec.decouper_scene(
        scene,
        pose_cible=pose_c,
        mode_exr_v1=mode_exr_v1,
        graine_exr_v1=graine_exr_v1,
        config=cfg_dec,
        verifier_ombres=verifier_ombres,
    )
    t_dec_only = time.perf_counter() - t_et0
    pts = geom["points"]
    n_geo = geom["normales"]
    hit_y = geom["hit_y"]
    hit_x = geom["hit_x"]
    pas_mm = float(geom.get("pas_mm", 0.5))
    tab_cible = geom.pop("tab_pose_cible")

    # 2) Accumulation en streaming : pose cible (deja mesuree) puis vues secondaires liberees une par une
    t_acc0 = time.perf_counter()
    accum = creer_accumulateurs_descripteurs(dec, cfg_desc)
    accumuler_depuis_tab_pose(accum, dec, tab_cible, n_geo, hit_y, hit_x, pas_mm=pas_mm)
    del tab_cible
    gc.collect()
    t_desc_cible = time.perf_counter() - t_acc0

    t_vues_sec = 0.0
    for pose_sec in poses_eff[1:]:
        p_s = int(pose_sec)
        t_p0 = time.perf_counter()
        pile_sec, _, _ = io_scene.charger_pile_exr(
            scene,
            p_s,
            soustraire_noir=True,
            mode_exr_v1=mode_exr_v1,
            graine_exr_v1=graine_exr_v1,
        )
        vis_sec = io_scene.visibilite_camera(scene, p_s, pts, n_geo)
        idx_sec, tab_sec = io_scene.mesures_pose_depuis_pile(
            scene,
            p_s,
            pts,
            n_geo,
            n_geo,
            pile_sec,
            visible=vis_sec,
            verifier_ombres=verifier_ombres,
        )
        del pile_sec
        if len(idx_sec) > 0:
            accumuler_depuis_tab_pose(
                accum,
                dec,
                tab_sec,
                n_geo[idx_sec],
                hit_y[idx_sec],
                hit_x[idx_sec],
                pas_mm=pas_mm,
            )
        del tab_sec, vis_sec, idx_sec
        gc.collect()
        t_vues_sec += time.perf_counter() - t_p0

    t_fin0 = time.perf_counter()
    desc = finaliser_descripteurs_regions(accum)
    if recol_delta_rel is not None:
        desc.diagnostics["recol_delta_rel"] = float(recol_delta_rel)
    t_fin = time.perf_counter() - t_fin0
    print(
        f"[extract] {getattr(scene, 'objet', '?')} R={dec.n_regions} E={dec.aretes.shape[0]} "
        f"vues={len(poses_eff)} | decoupage={t_dec_only:.2f}s desc_cible={t_desc_cible:.2f}s "
        f"vues_sec={t_vues_sec:.2f}s finalise={t_fin:.2f}s",
        flush=True,
    )
    return dec, desc, poses_eff


def _deduire_spec_depuis_chemin(chemin: Path) -> tuple[str | None, str, str | None]:
    """Deduit `(jeu, objet, tier)` depuis un chemin type `.../jeu/objet/mvps/d4` ou `.../spheres/lambertian`."""
    p = chemin.resolve()
    parts = [s for s in p.parts]
    low = [s.lower() for s in parts]
    if "spheres" in low:
        idx = low.index("spheres")
        cas = parts[idx + 1] if idx + 1 < len(parts) else p.name
        return "spheres", f"sphere_{cas.lower().replace('sphere_', '')}", "d4"
    if "mvps" in low:
        idx = low.index("mvps")
        tier = parts[idx + 1] if idx + 1 < len(parts) else None
        objet = parts[idx - 1] if idx - 1 >= 0 else p.name
        jeu = parts[idx - 2] if idx - 2 >= 0 else None
        return jeu, objet, tier
    return None, p.name, None


def segmenter_scene_spec(
    jeu: str,
    objet: str,
    tier: str,
    pose_cible: int,
    n_vues: int,
    recoloration_exr: str | None = None,
    calibration: ParametresCalibration | dict[str, Any] | str | Path | None = None,
    cache_dir: str | Path | None = None,
    config_decoupage: ConfigDecoupage | None = None,
    config_solveur: ConfigSolveur | dict[str, Any] | None = None,
    verifier_ombres: bool = True,
) -> ResultatSegmentation:
    """Point d'entree aligne avec `modal_bench.py` sous `GARDE_VERITE` stricte."""
    verifier_scene_autorisee(objet)
    cal = _normaliser_calibration(calibration)
    cfg_desc = cal.vers_config_descripteurs()
    n_v = max(1, int(n_vues))
    regime_v1 = n_v == 1

    cache_path: Path | None = None
    if cache_dir is not None:
        tag = f"p{int(pose_cible)}_v{n_v}"
        if recoloration_exr:
            tag += f"_{recoloration_exr}"
        cache_path = Path(cache_dir) / f"{jeu}_{objet}_{tier}_{tag}_desc.npz"

    GARDE_VERITE.reset()
    with GARDE_VERITE:
        t_tot = time.perf_counter()
        t_s = time.perf_counter()
        scene = _charger_scene_data(jeu=jeu, objet=objet, tier=tier)
        t_charge = time.perf_counter() - t_s
        if cache_path is not None and cache_path.is_file():
            from spectral_physique import decoupage as mod_dec

            t_s = time.perf_counter()
            dec, geom = mod_dec.decouper_scene(
                scene,
                pose_cible=int(pose_cible),
                mode_exr_v1=recoloration_exr,
                config=config_decoupage,
                verifier_ombres=verifier_ombres,
            )
            t_dec = time.perf_counter() - t_s
            t_desc = 0.0
            geom.pop("tab_pose_cible", None)
            desc = charger_cache_descripteurs(cache_path)
            poses_eff = [int(pose_cible)]
        else:
            t_s = time.perf_counter()
            dec, desc, poses_eff = extraire_decoupage_et_descripteurs_scene_data(
                scene,
                pose_cible=int(pose_cible),
                n_vues=n_v,
                mode_exr_v1=recoloration_exr,
                config_decoupage=config_decoupage,
                config_descripteurs=cfg_desc,
                verifier_ombres=verifier_ombres,
            )
            t_dec = time.perf_counter() - t_s
            t_desc = 0.0
            if cache_path is not None:
                sauvegarder_cache_descripteurs(cache_path, desc)
        del scene
        gc.collect()

        t_s = time.perf_counter()
        res = segmenter_depuis_regions(
            decoupage=dec,
            descripteurs=desc,
            config_solveur=config_solveur,
            calibration=cal,
            regime_v1=regime_v1,
        )
        t_solv = time.perf_counter() - t_s
        t_all = time.perf_counter() - t_tot
        print(
            f"[pipeline] {jeu}/{objet}/{tier} p={pose_cible} v={n_v} exr={recoloration_exr} "
            f"R={dec.n_regions} E={dec.aretes.shape[0]} K={res.k_pred} | "
            f"charge={t_charge:.2f}s dec+desc={t_dec:.2f}s solveur={t_solv:.2f}s total={t_all:.2f}s",
            flush=True,
        )

    if GARDE_VERITE.verite_open_count != 0:
        raise RuntimeError(
            f"Violation anti-triche : verite_open_count={GARDE_VERITE.verite_open_count} "
            f"chemins={GARDE_VERITE.chemins_bloques}"
        )

    res.diagnostics["jeu"] = str(jeu)
    res.diagnostics["objet"] = str(objet)
    res.diagnostics["tier"] = str(tier)
    res.diagnostics["pose_cible"] = int(pose_cible)
    res.diagnostics["n_vues"] = n_v
    res.diagnostics["poses_utilisees"] = poses_eff
    res.diagnostics["recoloration_exr"] = recoloration_exr
    res.diagnostics["recol_delta_rel"] = (
        0.0
        if recoloration_exr is None
        else desc.diagnostics.get("recol_delta_rel")
    )
    res.diagnostics["verite_open_count"] = 0
    return res


def segmenter_scene(
    chemin_scene: str | Path,
    poses: list[int] | None = None,
    regime_v1: bool = False,
    mode_exr_v1: str | None = None,
    config_decoupage: ConfigDecoupage | None = None,
    config_solveur: ConfigSolveur | None = None,
    calibration: ParametresCalibration | str | Path | None = None,
    cache_dir: str | Path | None = None,
    verifier_ombres: bool = True,
) -> ResultatSegmentation:
    """Execute la segmentation complete depuis un chemin de scene sous `GARDE_VERITE`."""
    chemin = Path(chemin_scene)
    verifier_scene_autorisee(chemin)
    jeu, objet, tier = _deduire_spec_depuis_chemin(chemin)
    cal = _normaliser_calibration(calibration)
    cfg_desc = cal.vers_config_descripteurs()

    # Si `MATERIALS_SEG_DATA` n'est pas defini, tente de le deduire depuis l'arborescence
    if "MATERIALS_SEG_DATA" not in os.environ:
        parts = [s.lower() for s in chemin.resolve().parts]
        for marker in ("synthetic-cluster", "synthetic", "martine"):
            if marker in parts:
                idx = parts.index(marker)
                os.environ["MATERIALS_SEG_DATA"] = str(Path(*chemin.resolve().parts[:idx]))
                break

    pose_c = int(poses[0]) if poses else 0
    n_v = 1 if regime_v1 else (len(poses) if poses else 8)

    GARDE_VERITE.reset()
    with GARDE_VERITE:
        scene = _charger_scene_data(jeu=jeu, objet=objet, tier=tier)
        dec, desc, poses_eff = extraire_decoupage_et_descripteurs_scene_data(
            scene,
            pose_cible=pose_c,
            n_vues=n_v,
            poses=poses,
            mode_exr_v1=mode_exr_v1,
            config_decoupage=config_decoupage,
            config_descripteurs=cfg_desc,
            verifier_ombres=verifier_ombres,
        )
        del scene
        gc.collect()
        if cache_dir is not None:
            tag = "v1" if regime_v1 else f"mv{len(poses_eff)}"
            if mode_exr_v1:
                tag += f"_{mode_exr_v1}"
            sauvegarder_cache_descripteurs(Path(cache_dir) / f"{objet}_{tag}_desc.npz", desc)
        res = segmenter_depuis_regions(
            decoupage=dec,
            descripteurs=desc,
            config_solveur=config_solveur,
            calibration=cal,
            regime_v1=regime_v1,
        )

    if GARDE_VERITE.verite_open_count != 0:
        raise RuntimeError(
            f"Violation anti-triche : verite_open_count={GARDE_VERITE.verite_open_count} "
            f"chemins={GARDE_VERITE.chemins_bloques}"
        )
    res.diagnostics["poses_utilisees"] = poses_eff
    res.diagnostics["verite_open_count"] = 0
    return res


def calibrer_depuis_specs(
    specs: list[tuple[str, str, str]] | None = None,
    *,
    n_vues: int = 8,
    pose_cible: int = 0,
    config_decoupage: ConfigDecoupage | None = None,
    verifier_ombres: bool = True,
) -> ParametresCalibration:
    """Calibration hors banc E002 STRICTEMENT sur `rock` d8 + 2 spheres d4 (`lambertian`, `specular`).

    Passe 1 sur `sphere_specular` pour figer l'illuminant `c_illum_rig`, puis extrait `rock` et
    `sphere_lambertian` avec cet illuminant figé.
    """
    specs_eff = specs or [
        ("martine", "sphere_specular", "d4"),
        ("martine", "sphere_lambertian", "d4"),
        ("martine", "rock", "d8"),
    ]
    # Passe 1 : sphere_lambertian pour figer `c_scale_rig`, sphere_specular pour `c_illum_rig`
    specs_tries = sorted(
        specs_eff,
        key=lambda s: (0 if "lambertian" in s[1].lower() else (1 if "specular" in s[1].lower() else 2), s[1]),
    )
    c_illum_rig: tuple[float, float, float] = (1.0, 1.0, 1.0)
    c_scale_rig: float = 1.0
    GARDE_VERITE.reset()
    with GARDE_VERITE:
        jeux: dict[str, tuple[ResultatDecoupage, DescripteursRegions]] = {}
        for jeu, objet, tier in specs_tries:
            verifier_scene_calibration(objet)
            verifier_scene_autorisee(objet)
            scene = _charger_scene_data(jeu=jeu, objet=objet, tier=tier)
            cfg_desc = ConfigDescripteurs(c_illum_rig=c_illum_rig, c_scale_rig=c_scale_rig)
            dec, desc, _ = extraire_decoupage_et_descripteurs_scene_data(
                scene,
                pose_cible=int(pose_cible),
                n_vues=max(1, int(n_vues)),
                config_decoupage=config_decoupage,
                config_descripteurs=cfg_desc,
                verifier_ombres=verifier_ombres,
            )
            if "lambertian" in objet.lower():
                rrl = desc.diagnostics.get("rho_raw_lum")
                is_obs_l = np.asarray(desc.diagnostics.get("is_obs", np.ones(desc.n_regions)), dtype=bool)
                if isinstance(rrl, np.ndarray) and rrl.size == desc.n_regions:
                    vr = rrl[is_obs_l]
                    vr = vr[vr > 1e-4]
                    if vr.size:
                        c_scale_new = float(np.clip(float(np.median(vr)) * np.pi / 0.55, 0.2, 20.0))
                        if abs(c_scale_new - c_scale_rig) > 0.05 * c_scale_rig:
                            c_scale_rig = c_scale_new
                            cfg_desc_re = ConfigDescripteurs(c_illum_rig=c_illum_rig, c_scale_rig=c_scale_rig)
                            dec, desc, _ = extraire_decoupage_et_descripteurs_scene_data(
                                scene,
                                pose_cible=int(pose_cible),
                                n_vues=max(1, int(n_vues)),
                                config_decoupage=config_decoupage,
                                config_descripteurs=cfg_desc_re,
                                verifier_ombres=verifier_ombres,
                            )
            if "specular" in objet.lower():
                ce = desc.diagnostics.get("c_illum_est")
                if isinstance(ce, np.ndarray) and ce.size == 3 and int(desc.diagnostics.get("c_illum_cnt", 0)) > 0:
                    ce_f = np.maximum(ce.astype(np.float64), 0.25)
                    ce_f /= float(np.mean(ce_f))
                    c_illum_rig = (float(ce_f[0]), float(ce_f[1]), float(ce_f[2]))
            del scene
            gc.collect()
            jeux[objet] = (dec, desc)
        cal = calibrer_hors_banc(jeux)
    if GARDE_VERITE.verite_open_count != 0:
        raise RuntimeError(f"Violation anti-triche pendant calibration : {GARDE_VERITE.verite_open_count}")
    return cal


def calibrer_depuis_dossiers(
    dossiers_scenes: dict[str, str | Path],
    config_decoupage: ConfigDecoupage | None = None,
    poses: list[int] | None = None,
) -> ParametresCalibration:
    """Calibration hors banc STRICTEMENT sur `rock` et les 2 spheres (`lambertian`, `specular`)."""
    GARDE_VERITE.reset()
    with GARDE_VERITE:
        jeux: dict[str, tuple[ResultatDecoupage, DescripteursRegions]] = {}
        for nom, chemin in dossiers_scenes.items():
            verifier_scene_calibration(nom)
            verifier_scene_autorisee(chemin)
            jeu, objet, tier = _deduire_spec_depuis_chemin(Path(chemin))
            scene = _charger_scene_data(jeu=jeu, objet=objet, tier=tier)
            dec, desc, _ = extraire_decoupage_et_descripteurs_scene_data(
                scene,
                pose_cible=int(poses[0]) if poses else 0,
                n_vues=len(poses) if poses else 8,
                poses=poses,
                config_decoupage=config_decoupage,
                config_descripteurs=ConfigDescripteurs(),
            )
            del scene
            gc.collect()
            jeux[nom] = (dec, desc)
        cal = calibrer_hors_banc(jeux)
    if GARDE_VERITE.verite_open_count != 0:
        raise RuntimeError(f"Violation anti-triche pendant calibration : {GARDE_VERITE.verite_open_count}")
    return cal
