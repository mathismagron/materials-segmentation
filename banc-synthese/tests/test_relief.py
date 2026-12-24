import json
import os
from pathlib import Path

import numpy as np
import pytest
import trimesh

from banc import relief
from banc.commun import intrinseques_tier


def test_subdivision_conforme_et_arrondie():
    s = trimesh.creation.icosphere(subdivisions=1, radius=10.0)
    v, f = np.asarray(s.vertices), np.asarray(s.faces)
    n = relief.normer(v)
    v2, f2, n2, _ = relief.subdiviser(v, f, normales=n)
    assert len(f2) == 4 * len(f)
    m = trimesh.Trimesh(v2, f2, process=False)
    assert m.is_watertight
    plat, _, _, _ = relief.subdiviser(v, f)
    ecart_phong = np.abs(np.linalg.norm(v2, axis=1) - 10).max()
    ecart_plat = np.abs(np.linalg.norm(plat, axis=1) - 10).max()
    assert ecart_phong < 0.5 * ecart_plat


def test_subdivision_garde_les_uv_par_coin():
    v = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0]])
    f = np.array([[0, 1, 2]])
    uv = np.array([[[0.0, 0], [1, 0], [0, 1]]])
    _, f2, _, uv2 = relief.subdiviser(v, f, uv=uv)
    assert uv2.shape == (4, 3, 2)
    assert np.allclose(uv2[3], [[0.5, 0], [0.5, 0.5], [0, 0.5]])


def test_toile_hauteur_et_moyenne():
    h = relief.tuile(lambda u, v: relief.toile(u, v, 1.0, 0.35), 8.0, 512)
    assert h.max() - h.min() <= 0.35 + 1e-9
    assert h.max() - h.min() > 0.3


def test_relief_isotrope_meme_pente():
    ref = relief.tuile(lambda u, v: relief.toile(u, v, 1.0, 0.35), 16.0, 512)
    iso = relief.isotrope_apparie(ref, graine=1)
    assert np.isclose(iso.std(), ref.std(), rtol=1e-6)
    assert np.isclose(relief.pente_rms_tuile(iso, 16.0), relief.pente_rms_tuile(ref, 16.0), rtol=0.15)


def test_soudure_par_position():
    v = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]])
    f = np.array([[0, 1, 2], [3, 5, 4]])
    v2, f2, _ = relief.souder(v, f)
    assert len(v2) == 4 and set(f2[0]) & set(f2[1]) == set(f2[0]) - {f2[0][0]}


def test_intrinseques_d4_comme_martine():
    racine = os.environ.get("MATERIALS_SEG_DATA")
    chemin = Path(racine or ".") / "martine" / "lego" / "mvps"
    if not (chemin / "d4" / "sfm.json").exists():
        pytest.skip("lego en d4 absent")
    d8 = json.loads((chemin / "d8" / "sfm.json").read_text(encoding="utf-8"))["intrinsics"][0]
    d4 = json.loads((chemin / "d4" / "sfm.json").read_text(encoding="utf-8"))["intrinsics"][0]
    calcule = intrinseques_tier(d8, "d4")
    assert int(calcule["width"]) == int(d4["width"]) and int(calcule["height"]) == int(d4["height"])
    assert np.allclose([float(x) for x in calcule["principalPoint"]], [float(x) for x in d4["principalPoint"]],
                       atol=1e-9)
