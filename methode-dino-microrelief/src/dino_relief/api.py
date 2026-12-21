"""Interface publique reutilisable de la methode `dino-microrelief` (pour hybridation inter-methodes).

Expose des fonctions autonomes et strictement aveugles a la couleur (P1, P8, `verite_open_count == 0`) :
- `extract_f14_view` et `calibrate_led_gains` : extraction lineaire hors-speculaire des micro-pentes F1-4.
- `extract_wphc_descriptors` : descripteurs de phase d'ondelettes invariants en rotation (0 parametre).
- `export_microrelief_region_features` : chargement des descripteurs `SpecFreeDINOv2DoRA` (+ WPHC) `[R, D]` + carte
  de super-regions `reg_map [Hb, Wb]` pret a fusionner dans n'importe quel solveur RAG ou neuronal.
- `attach_micro_features_from_pack` et `segment_multimaterial_rag` : fusion photometrie 2 plis + Q14 + micro-relief.
"""

from dino_relief.clustering import (
    CalibratedClusterConfig,
    apply_null_subspace_whitener,
    calibrate_clustering_from_nulls,
    cluster_regions_calibrated,
    fit_null_subspace_whitener,
    l2_normalize_rows,
)
from dino_relief.consistency_3d import evaluate_3d_multiview_consistency
from dino_relief.f14_microslope import calibrate_led_gains, extract_f14_view
from dino_relief.guard import AUDIT_GUARD, assert_scene_allowed
from dino_relief.photometry import (
    PhotometricRegions,
    calibrate_device_scale_from_spheres,
    extract_scene_photometric_regions,
)
from dino_relief.pipeline_full import (
    attach_micro_features_from_pack,
    export_microrelief_region_features,
    run_phase3_full_benchmark,
)
from dino_relief.rag_multimaterial import (
    MultiMaterialCalibConfig,
    calibrate_multimaterial_from_nulls,
    segment_multimaterial_rag,
)
from dino_relief.regions import extract_scene_f14_pack
from dino_relief.wphc import extract_wphc_descriptors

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
