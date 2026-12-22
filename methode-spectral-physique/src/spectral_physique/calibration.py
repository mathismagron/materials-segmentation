"""Calibration hors banc E002 STRICTEMENT sur `rock` et les deux spheres (`lambertian`, `specular`).

Estime `c_illum_rig [3]`, `plancher_bruit_relief`, `plancher_bruit_spec` et `tau_merge`.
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
    """Parametres physiques E002 calibres hors banc sur rock + spheres."""

    c_illum_rig: tuple[float, float, float] = (1.0, 1.0, 1.0)
    c_scale_rig: float = 1.0
    plancher_bruit_spec: float = 0.004
    plancher_bruit_relief: float = 0.012
    plancher_bandes_relief: tuple[float, ...] = (0.0, 0.0, 0.0, 0.0)
    echelle_f0: float = 1.0
    tau_merge: float = 0.46
    sigma_floor: float = 0.06
    tau_homogeneite: float = 0.25
    tau_fusion: float = 0.46
    tau_barriere: float = 0.46
    penalite_mdl: float = 1.0
    scenes_utilisees: tuple[str, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)

    def vers_config_descripteurs(self, base: ConfigDescripteurs | None = None) -> ConfigDescripteurs:
        b = base if base is not None else ConfigDescripteurs()
        return ConfigDescripteurs(
            bandes_cycles_mm=b.bandes_cycles_mm,
            edges_theta_h_deg=b.edges_theta_h_deg,
            bin_w=b.bin_w,
            nl_min=b.nl_min,
            nv_min=b.nv_min,
            cos_td_min=b.cos_td_min,
            theta_h_diff_deg=b.theta_h_diff_deg,
            seuil_saturation=b.seuil_saturation,
            seuil_sat_q14=b.seuil_sat_q14,
            exc_cap=b.exc_cap,
            knee_scale=b.knee_scale,
            chroma_deadzone=b.chroma_deadzone,
            c_illum_rig=self.c_illum_rig,
            c_scale_rig=self.c_scale_rig,
            echelle_f0=self.echelle_f0,
            plancher_bruit_spec=self.plancher_bruit_spec,
            plancher_bruit_relief=self.plancher_bruit_relief,
            plancher_bandes_relief=self.plancher_bandes_relief,
        )

    def vers_config_solveur(self, base: ConfigSolveur | None = None) -> ConfigSolveur:
        b = base if base is not None else ConfigSolveur()
        extra = dict(b.extra)
        extra["sigma_floor"] = self.sigma_floor
        extra["tau_merge"] = self.tau_merge
        return ConfigSolveur(
            poids_speculaire=b.poids_speculaire,
            poids_chroma_metal=b.poids_chroma_metal,
            poids_relief=b.poids_relief,
            tau_homogeneite=self.tau_homogeneite,
            tau_fusion=self.tau_merge,
            tau_barriere=self.tau_barriere,
            k_non_local=b.k_non_local,
            penalite_mdl=self.penalite_mdl,
            k_max=b.k_max,
            regime_v1=b.regime_v1,
            extra=extra,
        )


def calibrer_par_defaut() -> ParametresCalibration:
    """Parametres physiques E002 par defaut (avant calibration sur donnees reelles)."""
    return ParametresCalibration()


def calibrer_hors_banc(
    jeux_calibration: dict[str, tuple[ResultatDecoupage, DescripteursRegions]],
    f0_sphere_speculaire_ref: float = 0.85,
) -> ParametresCalibration:
    """Estime `c_illum_rig`, planchers de bruit et `tau_merge` sur `rock` + spheres uniquement."""
    if not jeux_calibration:
        raise ValueError("jeux_calibration ne peut pas etre vide")

    with GARDE_VERITE:
        for nom in jeux_calibration:
            verifier_scene_calibration(nom)

        from spectral_physique.solveur import _d_spec_scalaire, _extraire_stats_e002, distances_paires_regions

        bruits_spec: list[float] = []
        bruits_relief: list[float] = []
        d_nulls: list[float] = []
        c_illum_rig = (1.0, 1.0, 1.0)
        c_scale_vals: list[float] = []
        core_lamb: dict[str, np.ndarray] | None = None
        core_spec: dict[str, np.ndarray] | None = None

        for nom, (dec, desc) in jeux_calibration.items():
            nom_l = Path(str(nom).replace("\\", "/")).name.lower()
            st = _extraire_stats_e002(desc)
            is_obs = st["is_obs"]
            cav = np.asarray(desc.score_cavite, dtype=np.float64)
            coeur = is_obs & (cav <= 0.35)
            if int(coeur.sum()) < max(4, int(0.20 * desc.n_regions)):
                coeur = is_obs if is_obs.any() else np.ones(desc.n_regions, dtype=bool)

            # 1) Illuminant figé hors banc depuis les reflets neutres de `sphere_specular`
            if "specular" in nom_l:
                c_est = desc.diagnostics.get("c_illum_est")
                c_cnt = int(desc.diagnostics.get("c_illum_cnt", 0))
                if isinstance(c_est, np.ndarray) and c_est.size == 3 and c_cnt > 0:
                    ce = np.maximum(c_est.astype(np.float64), 0.25)
                    ce /= float(np.mean(ce))
                    c_illum_rig = (float(ce[0]), float(ce[1]), float(ce[2]))
                core_spec = {
                    "s1": st["s1"][coeur].sum(axis=0),
                    "s2": st["s2"][coeur].sum(axis=0),
                    "cnt": st["cnt"][coeur].sum(axis=0),
                    "bin_w": st["bin_w"],
                    "n": int(coeur.sum()),
                }

            # 2) Plancher bruit speculaire + echelle radiometrique scalaire `c_scale_rig` (`rock`, `lambertian`)
            if "lambertian" in nom_l or nom_l == "rock":
                s_res = desc.diagnostics.get("spec_resid_rms")
                if isinstance(s_res, np.ndarray) and s_res.size == desc.n_regions:
                    bruits_spec.append(float(np.percentile(s_res[coeur], 90.0)))
                rrl = desc.diagnostics.get("rho_raw_lum")
                if isinstance(rrl, np.ndarray) and rrl.size == desc.n_regions and "lambertian" in nom_l:
                    vals_r = rrl[coeur]
                    vals_r = vals_r[vals_r > 1e-4]
                    if vals_r.size:
                        c_scale_vals.append(float(np.clip(float(np.median(vals_r)) * np.pi / 0.55, 0.2, 20.0)))
                if "lambertian" in nom_l:
                    core_lamb = {
                        "s1": st["s1"][coeur].sum(axis=0),
                        "s2": st["s2"][coeur].sum(axis=0),
                        "cnt": st["cnt"][coeur].sum(axis=0),
                        "bin_w": st["bin_w"],
                        "n": int(coeur.sum()),
                    }

            # 3) Plancher bruit relief sur les 2 spheres lisses (`lambertian`, `specular`)
            if "lambertian" in nom_l or "specular" in nom_l:
                e_rel = np.asarray(desc.energie_relief, dtype=np.float64)
                if e_rel.size == desc.n_regions:
                    bruits_relief.append(float(np.percentile(e_rel[coeur], 90.0)))

            # 4) Distribution nulle intra-coeur (aretes internes entre regions du coeur)
            if dec.aretes.shape[0] > 0:
                aretes = np.asarray(dec.aretes, dtype=np.int32)
                ok_e = coeur[aretes[:, 0]] & coeur[aretes[:, 1]]
                if ok_e.any():
                    d_e = distances_paires_regions(desc, aretes[ok_e], ConfigSolveur())
                    if d_e.size:
                        d_nulls.append(float(np.percentile(d_e, 95.0)))

        plancher_spec = float(np.clip(max(bruits_spec) * 1.15, 0.002, 0.08)) if bruits_spec else 0.004
        plancher_rel = float(np.clip(max(bruits_relief) * 1.15, 0.004, 0.12)) if bruits_relief else 0.012

        # Separation hors banc `lamb` vs `spec`
        sep_sp = 0.0
        if core_lamb is not None and core_spec is not None:
            sep_sp, _ = _d_spec_scalaire(
                core_lamb["s1"], core_lamb["s2"], core_lamb["cnt"],
                core_spec["s1"], core_spec["s2"], core_spec["cnt"],
                core_lamb["bin_w"],
                n_a=core_lamb["n"], n_b=core_spec["n"],
            )

        d_null = float(np.median(d_nulls)) if d_nulls else 0.22
        c_scale_rig = float(np.clip(float(np.median(c_scale_vals)), 0.2, 20.0)) if c_scale_vals else 1.0
        tau_merge = float(max(1.45 * d_null, 0.16 * sep_sp, 0.55))

        return ParametresCalibration(
            c_illum_rig=c_illum_rig,
            c_scale_rig=c_scale_rig,
            plancher_bruit_spec=plancher_spec,
            plancher_bruit_relief=plancher_rel,
            plancher_bandes_relief=(0.0, 0.0, 0.0, 0.0),
            echelle_f0=1.0,
            tau_merge=tau_merge,
            sigma_floor=float(np.clip(0.25 * tau_merge, 0.05, 0.15)),
            tau_homogeneite=tau_merge,
            tau_fusion=tau_merge,
            tau_barriere=tau_merge,
            penalite_mdl=1.0,
            scenes_utilisees=tuple(sorted(jeux_calibration.keys())),
            details={
                "c_illum_rig": list(c_illum_rig),
                "c_scale_rig": c_scale_rig,
                "bruits_spec_obs": bruits_spec,
                "bruits_relief_obs": bruits_relief,
                "d_null_q95_obs": d_nulls,
                "d_null_max": d_null,
                "sep_lamb_spec": sep_sp,
                "tau_merge": tau_merge,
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
    if "c_illum_rig" in data:
        ci = data["c_illum_rig"]
        data["c_illum_rig"] = (float(ci[0]), float(ci[1]), float(ci[2]))
    data["scenes_utilisees"] = tuple(str(x) for x in data.get("scenes_utilisees", ()))
    return ParametresCalibration(**data)
