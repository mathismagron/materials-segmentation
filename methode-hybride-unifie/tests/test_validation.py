import numpy as np
import pytest

from hybride_unifie.cli import verifier_entrees_micro
from hybride_unifie.ablation_fusion import confirmer_corridor, reconcilier_groupes
from hybride_unifie.microrelief.pipeline_full import export_microrelief_region_features


def test_confirmation_independante_des_identifiants():
    fusion = np.array([[-1, 0, 0, 0, 0, 1, 1]])
    corridor = np.array([[-1, 0, 0, 1, 1, 1, 1]])
    geo = np.array([[-1, 9, 9, 9, 2, 2, 2]])
    m = fusion >= 0
    result = confirmer_corridor(fusion, corridor, geo, m)
    np.testing.assert_array_equal(result, [[-1, 0, 0, 0, 1, 1, 1]])
    np.testing.assert_array_equal(confirmer_corridor(fusion, corridor, geo * 0, m), corridor)
    with pytest.raises(ValueError, match="incomplète"):
        confirmer_corridor(fusion, corridor, -geo, m)


def test_reconciliation_preserve_classes_fines_et_non_appariees():
    m1 = np.zeros((40, 40), dtype=int)
    m1[:, 20:] = 1
    hybride = m1.copy()
    hybride[2:12, 21:31] = 0
    hybride[15:17, 22:32] = 0
    hybride[20:35, 18:22] = 2
    attendu = hybride.copy()
    attendu[2:12, 21:31] = 1
    masque = np.ones_like(m1, dtype=bool)
    np.testing.assert_array_equal(reconcilier_groupes(hybride, m1, masque, 1.0), attendu)
    np.testing.assert_array_equal(reconcilier_groupes(hybride, m1, masque, 0.1), hybride)


def test_micro_refuse_omissions_et_repli_v1(tmp_path):
    for dossier in ("packs", "zeroshot_v16", "dora_v16"):
        (tmp_path / dossier).mkdir()
    with pytest.raises(FileNotFoundError, match="null_flat_glossy_print"):
        verifier_entrees_micro(tmp_path)
    for nom in ("null_flat_glossy_print", "null_uniform_weave", "null_bicolor_curved_weave",
                "rock_d8_v16", "sneakers_d4_v16"):
        v = 16 if nom.endswith("_v16") else 1
        np.savez(tmp_path / "packs" / f"{nom}.npz", poses=np.arange(v))
        np.savez(tmp_path / "zeroshot_v16" / f"{nom}_dino.npz", **{f"v{v}_geomicro_multi": [1]})
        fichier = tmp_path / "dora_v16" / f"{nom}_dora_dino.npz"
        np.savez(fichier, **{f"v{v}_geomicro_dora_dino": [1]})
    verifier_entrees_micro(tmp_path)
    np.savez(fichier, v1_geomicro_dora_dino=[1])
    with pytest.raises(FileNotFoundError, match="v16_geomicro_dora_dino"):
        verifier_entrees_micro(tmp_path)
    verifier_entrees_micro(tmp_path, sans_dora=True)


def test_ablation_dino_ne_remplace_pas_dora_implicitement(tmp_path):
    pack, dora, zs = [tmp_path / f"{n}.npz" for n in ("pack", "dora", "zs")]
    np.savez(pack, reg_geomicro_map=[[0]], bbox_0=[0, 1, 0, 1], shape_full=[1, 1],
             reg_geomicro_areas=[1], reg_geomicro_edges=[], reg_geomicro_edge_len=[])
    np.savez(dora, v16_geomicro_dora_dino=[[3, 0]])
    np.savez(zs, v16_geomicro_multi=[[0, 4]])
    opts = dict(zs_dino_npz=zs, v_tag="v16", zs_weight=1.0)
    avec = export_microrelief_region_features(pack, dora, **opts)
    sans = export_microrelief_region_features(pack, None, **opts)
    np.testing.assert_allclose(avec["features"], np.array([[1, 0, 0, 1]]) / np.sqrt(2))
    np.testing.assert_allclose(sans["features"], [[0, 1]])
    with pytest.raises(ValueError, match="DINOv2"):
        export_microrelief_region_features(pack, None)
