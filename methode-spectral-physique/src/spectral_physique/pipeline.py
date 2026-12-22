"""Orchestration bout en bout sous GARDE_VERITE (`verite_open_count == 0`).

Expose des points d'entree purs (tableaux / contrats `types.py`) utilisables par `eval_runner.py`,
`modal_bench.py` et les tests, ainsi qu'un point d'entree par dossier de scene qui appelle
dynamiquement `io_scene` et `decoupage` lorsqu'ils sont presents.
"""

from __future__ import annotations

import importlib
from pathlib import Path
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
    calculer_descripteurs_regions,
    charger_cache_descripteurs,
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
    config_solveur: ConfigSolveur | None = None,
    calibration: ParametresCalibration | None = None,
    regime_v1: bool | None = None,
) -> ResultatSegmentation:
    """Segmente a partir des contrats `ResultatDecoupage` et `DescripteursRegions`."""
    cal = calibration if calibration is not None else calibrer_par_defaut()
    cfg = cal.vers_config_solveur(config_solveur)
    if regime_v1 is not None:
        cfg = ConfigSolveur(
            poids_speculaire=cfg.poids_speculaire,
            poids_chroma_metal=cfg.poids_chroma_metal,
            poids_relief=cfg.poids_relief,
            tau_homogeneite=cfg.tau_homogeneite,
            tau_fusion=cfg.tau_fusion,
            tau_barriere=cfg.tau_barriere,
            k_non_local=cfg.k_non_local,
            penalite_mdl=cfg.penalite_mdl,
            k_max=cfg.k_max,
            regime_v1=regime_v1,
            extra=dict(cfg.extra),
        )
    res = resoudre_segmentation(decoupage, descripteurs, cfg)
    # Garde Q16 stricte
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


def _convertir_en_observation(brute: Any) -> ObservationVue:
    """Convertit un `ObservationVue` ou un dictionnaire/objet duck-type issu de `io_scene`."""
    if isinstance(brute, ObservationVue):
        return brute
    if isinstance(brute, dict):
        return ObservationVue(
            images=brute["images"],
            masque=brute["masque"],
            normales=brute["normales"],
            positions_3d=brute["positions_3d"],
            dirs_led=brute["dirs_led"],
            dirs_vue=brute["dirs_vue"],
            irradiances=brute.get("irradiances"),
            visibilite=brute.get("visibilite"),
            valides_led=brute.get("valides_led"),
            echelle_mm_par_px=brute.get("echelle_mm_par_px"),
            pose_id=brute.get("pose_id", 0),
            meta=dict(brute.get("meta", {})),
        )
    return ObservationVue(
        images=brute.images,
        masque=brute.masque,
        normales=brute.normales,
        positions_3d=brute.positions_3d,
        dirs_led=brute.dirs_led,
        dirs_vue=brute.dirs_vue,
        irradiances=getattr(brute, "irradiances", None),
        visibilite=getattr(brute, "visibilite", None),
        valides_led=getattr(brute, "valides_led", None),
        echelle_mm_par_px=getattr(brute, "echelle_mm_par_px", None),
        pose_id=getattr(brute, "pose_id", 0),
        meta=dict(getattr(brute, "meta", {})),
    )


def _charger_modules_io_decoupage() -> tuple[Any, Any]:
    try:
        io_mod = importlib.import_module("spectral_physique.io_scene")
        dec_mod = importlib.import_module("spectral_physique.decoupage")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Les modules `io_scene` et `decoupage` doivent etre presents pour segmenter depuis un dossier scene."
        ) from exc
    return io_mod, dec_mod


def _invoquer_chargement_scene(io_mod: Any, chemin_scene: Path, poses: list[int] | None, mode_exr_v1: str | None) -> list[ObservationVue]:
    if hasattr(io_mod, "charger_observations_scene"):
        brutes = io_mod.charger_observations_scene(chemin_scene, poses=poses, mode_exr_v1=mode_exr_v1)
    elif hasattr(io_mod, "charger_scene"):
        brutes = io_mod.charger_scene(chemin_scene, poses=poses)
    else:
        raise RuntimeError("API de chargement absente dans `spectral_physique.io_scene`.")
    if not isinstance(brutes, (list, tuple)):
        brutes = [brutes]
    return [_convertir_en_observation(b) for b in brutes]


def _invoquer_decoupage(dec_mod: Any, obs_cible: ObservationVue, config_decoupage: ConfigDecoupage) -> ResultatDecoupage:
    if hasattr(dec_mod, "decouper_vue"):
        return dec_mod.decouper_vue(obs_cible, config_decoupage)
    if hasattr(dec_mod, "decouper_superpixels"):
        return dec_mod.decouper_superpixels(obs_cible, config_decoupage)
    raise RuntimeError("API de decoupage absente dans `spectral_physique.decoupage`.")


def segmenter_scene(
    chemin_scene: str | Path,
    poses: list[int] | None = None,
    regime_v1: bool = False,
    mode_exr_v1: str | None = None,
    config_decoupage: ConfigDecoupage | None = None,
    config_solveur: ConfigSolveur | None = None,
    calibration: ParametresCalibration | str | Path | None = None,
    cache_dir: str | Path | None = None,
) -> ResultatSegmentation:
    """Execute la segmentation complete d'une scene sous GARDE_VERITE stricte."""
    chemin = Path(chemin_scene)
    verifier_scene_autorisee(chemin)

    if isinstance(calibration, (str, Path)):
        cal = charger_calibration(calibration)
    elif calibration is None:
        cal = calibrer_par_defaut()
    else:
        cal = calibration

    cfg_dec = config_decoupage if config_decoupage is not None else ConfigDecoupage()
    cache_path = None
    if cache_dir is not None:
        tag = f"v1" if regime_v1 else f"mv{len(poses) if poses else 'auto'}"
        if mode_exr_v1:
            tag += f"_{mode_exr_v1}"
        cache_path = Path(cache_dir) / f"{chemin.name}_{tag}_desc.npz"

    GARDE_VERITE.reset()
    with GARDE_VERITE:
        io_mod, dec_mod = _charger_modules_io_decoupage()
        obs_list = _invoquer_chargement_scene(io_mod, chemin, poses=poses, mode_exr_v1=mode_exr_v1)
        if not obs_list:
            raise ValueError(f"Aucune vue chargee pour {chemin}")
        dec = _invoquer_decoupage(dec_mod, obs_list[0], cfg_dec)
        _, res = segmenter_depuis_observations(
            observations=obs_list,
            decoupage=dec,
            config_solveur=config_solveur,
            calibration=cal,
            regime_v1=regime_v1,
            cache_descripteurs=cache_path,
        )
    if GARDE_VERITE.verite_open_count != 0:
        raise RuntimeError(
            f"Violation anti-triche : verite_open_count={GARDE_VERITE.verite_open_count} "
            f"chemins={GARDE_VERITE.chemins_bloques}"
        )
    res.diagnostics["verite_open_count"] = 0
    return res


def calibrer_depuis_dossiers(
    dossiers_scenes: dict[str, str | Path],
    config_decoupage: ConfigDecoupage | None = None,
    poses: list[int] | None = None,
) -> ParametresCalibration:
    """Calibration hors banc STRICTEMENT sur `rock` et les 2 spheres (`lambertian`, `specular`)."""
    cfg_dec = config_decoupage if config_decoupage is not None else ConfigDecoupage()
    GARDE_VERITE.reset()
    with GARDE_VERITE:
        io_mod, dec_mod = _charger_modules_io_decoupage()
        jeux: dict[str, tuple[ResultatDecoupage, DescripteursRegions]] = {}
        for nom, chemin in dossiers_scenes.items():
            verifier_scene_calibration(nom)
            verifier_scene_autorisee(chemin)
            obs_list = _invoquer_chargement_scene(io_mod, Path(chemin), poses=poses, mode_exr_v1=None)
            dec = _invoquer_decoupage(dec_mod, obs_list[0], cfg_dec)
            desc = calculer_descripteurs_regions(obs_list, dec, ConfigDescripteurs())
            jeux[nom] = (dec, desc)
        cal = calibrer_hors_banc(jeux)
    if GARDE_VERITE.verite_open_count != 0:
        raise RuntimeError(f"Violation anti-triche pendant calibration : {GARDE_VERITE.verite_open_count}")
    return cal


def _resoudre_chemin_scene(jeu: str, objet: str, tier: str) -> Path:
    """Resout le dossier de donnees d'une scene depuis `MATERIALS_SEG_DATA` sans jamais lire `verite/`."""
    import os

    racine_env = os.environ.get("MATERIALS_SEG_DATA", "")
    if not racine_env:
        raise EnvironmentError("Variable d'environnement MATERIALS_SEG_DATA non definie.")
    racine = Path(racine_env)
    jeu_l = str(jeu).lower().strip()
    obj_l = str(objet).lower().strip()

    candidats: list[Path] = []
    if jeu_l in ("sphere", "spheres", "calibration"):
        nom_s = obj_l.replace("sphere_", "")
        candidats.extend(
            [
                racine / "martine" / "calibration" / "spheres" / nom_s,
                racine / "calibration" / "spheres" / nom_s,
                racine / "martine" / obj_l,
            ]
        )
    elif jeu_l in ("martine", "reel", "real"):
        candidats.extend(
            [
                racine / "martine" / objet / "mvps" / tier,
                racine / "martine" / objet,
            ]
        )
    else:
        candidats.extend(
            [
                racine / "synthetic" / objet / "mvps" / tier,
                racine / "synthetic" / objet,
                racine / "synthetic-cluster" / objet / "mvps" / tier,
                racine / "synthetic-cluster" / objet,
                racine / jeu / objet / "mvps" / tier,
                racine / jeu / objet,
            ]
        )

    for cand in candidats:
        if cand.exists():
            verifier_scene_autorisee(cand)
            return cand
    raise FileNotFoundError(f"Scene introuvable pour ({jeu!r}, {objet!r}, {tier!r}) sous {racine}")


def segmenter_scene_spec(
    jeu: str,
    objet: str,
    tier: str,
    pose_cible: int,
    n_vues: int,
    recoloration_exr: str | None = None,
    calibration: ParametresCalibration | dict[str, Any] | str | Path | None = None,
    cache_dir: str | Path | None = None,
) -> ResultatSegmentation:
    """Point d'entree aligne avec `modal_bench.py` sous `GARDE_VERITE` stricte."""
    verifier_scene_autorisee(objet)
    chemin = _resoudre_chemin_scene(jeu, objet, tier)

    cal_obj: ParametresCalibration | str | Path | None
    if isinstance(calibration, dict):
        d = dict(calibration)
        if "plancher_bandes_relief" in d:
            d["plancher_bandes_relief"] = tuple(float(x) for x in d["plancher_bandes_relief"])
        if "scenes_utilisees" in d:
            d["scenes_utilisees"] = tuple(str(x) for x in d["scenes_utilisees"])
        cal_obj = ParametresCalibration(**d)
    else:
        cal_obj = calibration

    n_v = max(1, int(n_vues))
    regime_v1 = n_v == 1
    if regime_v1:
        poses: list[int] | None = [int(pose_cible)]
    else:
        # Poses deterministes alignees (pose_cible placee en premier)
        ordre_defaut = [int(pose_cible), 0, 24, 73, 8, 10, 77, 83, 13]
        poses = []
        for p in ordre_defaut:
            if p not in poses:
                poses.append(p)
            if len(poses) >= n_v:
                break

    res = segmenter_scene(
        chemin_scene=chemin,
        poses=poses,
        regime_v1=regime_v1,
        mode_exr_v1=recoloration_exr,
        calibration=cal_obj,
        cache_dir=cache_dir,
    )
    res.diagnostics["jeu"] = str(jeu)
    res.diagnostics["objet"] = str(objet)
    res.diagnostics["tier"] = str(tier)
    res.diagnostics["pose_cible"] = int(pose_cible)
    res.diagnostics["n_vues"] = n_v
    res.diagnostics["recoloration_exr"] = recoloration_exr
    res.diagnostics["verite_open_count"] = 0
    return res
