"""Calibration hors banc STRICTEMENT sur `rock` et les deux spheres (`lambertian`, `specular`).

Garantit zero fuite de verite terrain (`GARDE_VERITE`) et refuse tout autre objet pour la calibration.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any

import numpy as np

from spectral_physique.descripteurs import ConfigDescripteurs
from spectral_physique.garde import GARDE_VERITE, verifier_scene_autorisee
from spectral_physique.types import ConfigSolveur, DescripteursRegions, ResultatDecoupage

SCENES_CALIBRATION_AUTORISEES = frozenset(
    {
        "rock",
        "lambertian",
        "specular",
        "sphere_lambertian",
        "sphere_specular",
    }
)


def verifier_scene_calibration(nom_scene: str) -> None:
    """Autorise uniquement `rock` et les deux spheres de calibration pour la calibration hors banc."""
    verifier_scene_autorisee(nom_scene)
    norm = Path(str(nom_scene).replace("\\", "/")).name.lower()
    if norm not in SCENES_CALIBRATION_AUTORISEES:
        raise PermissionError(
            f"Scene interdite pour la calibration hors banc : {nom_scene!r} "
            f"(autorisees : {sorted(SCENES_CALIBRATION_AUTORISEES)})"
        )


@dataclass(frozen=True)
class ParametresCalibration:
    """Parametres physiques calibres hors banc sur rock + spheres."""

    plancher_bruit_spec: float = 0.004
    plancher_bruit_relief: float = 0.008
    plancher_bandes_relief: tuple[float, ...] = (0.0, 0.0, 0.0, 0.0)
    echelle_f0: float = 1.0
    sigma_floor: float = 0.06
    tau_homogeneite: float = 0.22
    tau_fusion: float = 0.34
    tau_barriere: float = 0.32
    penalite_mdl: float = 1.0
    scenes_utilisees: tuple[str, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)

    def vers_config_descripteurs(self, base: ConfigDescripteurs | None = None) -> ConfigDescripteurs:
        b = base if base is not None else ConfigDescripteurs()
        return ConfigDescripteurs(
            alphas_ggx=b.alphas_ggx,
            bandes_cycles_mm=b.bandes_cycles_mm,
            cos_min=b.cos_min,
            seuil_saturation=b.seuil_saturation,
            ridge_nnls=b.ridge_nnls,
            n_bins_theta_h=b.n_bins_theta_h,
            n_iter_irls=b.n_iter_irls,
            echelle_f0=self.echelle_f0,
            plancher_bruit_spec=self.plancher_bruit_spec,
            plancher_bruit_relief=self.plancher_bruit_relief,
            plancher_bandes_relief=self.plancher_bandes_relief,
        )

    def vers_config_solveur(self, base: ConfigSolveur | None = None) -> ConfigSolveur:
        b = base if base is not None else ConfigSolveur()
        extra = dict(b.extra)
        extra["sigma_floor"] = self.sigma_floor
        return ConfigSolveur(
            poids_speculaire=b.poids_speculaire,
            poids_chroma_metal=b.poids_chroma_metal,
            poids_relief=b.poids_relief,
            tau_homogeneite=self.tau_homogeneite,
            tau_fusion=self.tau_fusion,
            tau_barriere=self.tau_barriere,
            k_non_local=b.k_non_local,
            penalite_mdl=self.penalite_mdl,
            k_max=b.k_max,
            regime_v1=b.regime_v1,
            extra=extra,
        )


def calibrer_par_defaut() -> ParametresCalibration:
    """Parametres physiques par defaut (avant calibration sur donnees reelles)."""
    return ParametresCalibration()


def calibrer_hors_banc(
    jeux_calibration: dict[str, tuple[ResultatDecoupage, DescripteursRegions]],
    f0_sphere_speculaire_ref: float = 0.85,
) -> ParametresCalibration:
    """Estime les planchers de bruit et seuils d'homogeneite sur `rock` + spheres uniquement."""
    if not jeux_calibration:
        raise ValueError("jeux_calibration ne peut pas etre vide")

    with GARDE_VERITE:
        for nom in jeux_calibration:
            verifier_scene_calibration(nom)

        bruits_spec: list[float] = []
        bruits_relief: list[float] = []
        bandes_lisses: list[np.ndarray] = []
        q90_intra: list[float] = []
        med_step_intra: list[float] = []
        echelle_f0 = 1.0

        from spectral_physique.solveur import distances_paires_regions

        for nom, (dec, desc) in jeux_calibration.items():
            nom_l = Path(str(nom).replace("\\", "/")).name.lower()
            obs = np.asarray(desc.observabilite, dtype=np.float64)
            fiables = obs >= 0.25
            if not fiables.any():
                fiables = np.ones(desc.n_regions, dtype=bool)

            # Plancher de bruit speculaire sur les objets mates (`lambertian`, `rock`)
            if "lambertian" in nom_l or nom_l == "rock":
                s_res = desc.diagnostics.get("spec_resid_rms")
                if isinstance(s_res, np.ndarray) and s_res.size == desc.n_regions:
                    bruits_spec.append(float(np.percentile(s_res[fiables], 90.0)))

            # Plancher de bruit de micro-relief sur les spheres lisses (`lambertian`, `specular`)
            if "lambertian" in nom_l or "specular" in nom_l:
                e_rel = np.asarray(desc.energie_relief, dtype=np.float64)
                if e_rel.size == desc.n_regions:
                    bruits_relief.append(float(np.percentile(e_rel[fiables], 90.0)))
                r_sp = np.asarray(desc.relief_spectral, dtype=np.float64)
                if r_sp.ndim == 2 and r_sp.shape[1] >= 4:
                    bandes_lisses.append(np.percentile(r_sp[fiables, :4], 90.0, axis=0))

            # Recalage optionnel d'exposition sur la sphere speculaire de reference
            if "specular" in nom_l:
                f0_vals = np.asarray(desc.energie_speculaire, dtype=np.float64)[fiables]
                f0_pos = f0_vals[f0_vals > 1e-4]
                if f0_pos.size:
                    f0_med = float(np.median(f0_pos))
                    # Evite les facteurs aberrants si la sphere est deja calibree
                    ratio = f0_sphere_speculaire_ref / max(f0_med, 1e-6)
                    if 0.1 <= ratio <= 10.0:
                        echelle_f0 = ratio

            # Dispersion intra-materiau mesuree sur des objets homogenes (K=1 garanti)
            if dec.aretes.shape[0] > 0:
                d_edges = distances_paires_regions(desc, dec.aretes, ConfigSolveur())
                if d_edges.size:
                    med_step_intra.append(float(np.median(d_edges)))
                    q90_intra.append(float(np.percentile(d_edges, 95.0)))

        plancher_spec = float(np.clip(max(bruits_spec) * 1.15, 0.002, 0.08)) if bruits_spec else 0.004
        plancher_rel = float(np.clip(max(bruits_relief) * 1.15, 0.004, 0.12)) if bruits_relief else 0.008
        if bandes_lisses:
            b_arr = np.max(np.stack(bandes_lisses, axis=0), axis=0) * 1.10
            plancher_bandes = tuple(float(max(0.0, x)) for x in b_arr)
        else:
            plancher_bandes = (0.0, 0.0, 0.0, 0.0)

        sigma_floor = float(np.clip(max(med_step_intra, default=0.05) * 1.25, 0.04, 0.18))
        base_intra = float(max(q90_intra, default=0.14))
        tau_homog = float(np.clip(max(0.20, 1.35 * base_intra), 0.18, 0.45))
        tau_fusion = float(np.clip(max(0.30, 1.75 * base_intra), 0.25, 0.65))
        tau_barriere = float(np.clip(max(0.28, 1.65 * base_intra), 0.24, 0.60))

        return ParametresCalibration(
            plancher_bruit_spec=plancher_spec,
            plancher_bruit_relief=plancher_rel,
            plancher_bandes_relief=plancher_bandes,
            echelle_f0=echelle_f0,
            sigma_floor=sigma_floor,
            tau_homogeneite=tau_homog,
            tau_fusion=tau_fusion,
            tau_barriere=tau_barriere,
            penalite_mdl=1.0,
            scenes_utilisees=tuple(sorted(jeux_calibration.keys())),
            details={
                "bruits_spec_obs": bruits_spec,
                "bruits_relief_obs": bruits_relief,
                "q90_intra_obs": q90_intra,
                "med_step_intra_obs": med_step_intra,
            },
        )


def sauvegarder_calibration(chemin: str | Path, cal: ParametresCalibration) -> Path:
    cible = Path(chemin)
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text(json.dumps(asdict(cal), indent=2, sort_keys=True), encoding="utf-8")
    return cible


def charger_calibration(chemin: str | Path) -> ParametresCalibration:
    data = json.loads(Path(chemin).read_text(encoding="utf-8"))
    data["plancher_bandes_relief"] = tuple(float(x) for x in data.get("plancher_bandes_relief", (0.0, 0.0, 0.0, 0.0)))
    data["scenes_utilisees"] = tuple(str(x) for x in data.get("scenes_utilisees", ()))
    return ParametresCalibration(**data)
