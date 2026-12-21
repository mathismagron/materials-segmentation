# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Interface publique reutilisable de la methode `dino-microrelief` (pour hybridation inter-methodes).

Expose des fonctions autonomes et strictement aveugles a la couleur (P1, P8, `verite_open_count == 0`) :
- `extract_f14_view` et `calibrate_led_gains` : extraction lineaire hors-speculaire des micro-pentes F1-4.
- `extract_wphc_descriptors` : descripteurs de phase d'ondelettes invariants en rotation (0 parametre).
- `export_microrelief_region_features` : chargement des descripteurs `SpecFreeDINOv2DoRA` (+ WPHC) `[R, D]` + carte
  de super-regions `reg_map [Hb, Wb]` pret a fusionner dans n'importe quel solveur RAG ou neuronal.
- `attach_micro_features_from_pack` et `segment_multimaterial_rag` : fusion photometrie 2 plis + Q14 + micro-relief.
"""

from hybride_unifie.microrelief.clustering import (
    CalibratedClusterConfig,
    apply_null_subspace_whitener,
    calibrate_clustering_from_nulls,
    cluster_regions_calibrated,
    fit_null_subspace_whitener,
    l2_normalize_rows,
)
from hybride_unifie.microrelief.consistency_3d import evaluate_3d_multiview_consistency
from hybride_unifie.microrelief.f14_microslope import calibrate_led_gains, extract_f14_view
from hybride_unifie.microrelief.guard import AUDIT_GUARD, assert_scene_allowed
from hybride_unifie.microrelief.photometry import (
    PhotometricRegions,
    calibrate_device_scale_from_spheres,
    extract_scene_photometric_regions,
)
from hybride_unifie.microrelief.pipeline_full import (
    attach_micro_features_from_pack,
    export_microrelief_region_features,
    run_phase3_full_benchmark,
)
from hybride_unifie.microrelief.rag_multimaterial import (
    MultiMaterialCalibConfig,
    calibrate_multimaterial_from_nulls,
    segment_multimaterial_rag,
)
from hybride_unifie.microrelief.regions import extract_scene_f14_pack
from hybride_unifie.microrelief.wphc import extract_wphc_descriptors

__all__ = [
    "AUDIT_GUARD",
    "CalibratedClusterConfig",
    "MultiMaterialCalibConfig",
    "PhotometricRegions",
    "apply_null_subspace_whitener",
    "assert_scene_allowed",
    "attach_micro_features_from_pack",
    "calibrate_clustering_from_nulls",
    "calibrate_device_scale_from_spheres",
    "calibrate_led_gains",
    "calibrate_multimaterial_from_nulls",
    "cluster_regions_calibrated",
    "evaluate_3d_multiview_consistency",
    "export_microrelief_region_features",
    "extract_f14_view",
    "extract_scene_f14_pack",
    "extract_scene_photometric_regions",
    "extract_wphc_descriptors",
    "fit_null_subspace_whitener",
    "l2_normalize_rows",
    "run_phase3_full_benchmark",
    "segment_multimaterial_rag",
]
