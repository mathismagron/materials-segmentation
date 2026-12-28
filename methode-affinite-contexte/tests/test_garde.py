import pytest

from affinite_contexte.garde import GARDE_VERITE, chemin_ferme, scene_fermee


def test_objets_fermes():
    for c in ("D:/materials-seg-data/martine/straw_hat/gt/gt.ply", "/vol/hf/martine/straw_hat/gt.tar",
              "/tmp/donnees/synthetic/graine30001/x.exr", "/vol/hf/synthetic/30999.tar",
              "/vol/hf/.cache/huggingface/download/martine/straw_hat/x"):
        assert chemin_ferme(c), c
    assert not chemin_ferme("/vol/hf/.cache/huggingface/download/martine/calibration/tmp_30810dfd-4842")
    assert not chemin_ferme("D:/materials-seg-data/martine/moka_pot/gt/gt.ply")
    assert scene_fermee("straw_hat") and not scene_fermee("plate") and scene_fermee("lot_30012") and not scene_fermee("rock")


def test_verite_bloquee_pendant_la_prediction(tmp_path):
    f = tmp_path / "verite" / "a.txt"
    f.parent.mkdir()
    f.write_text("x")
    avant = GARDE_VERITE.verite_open_count
    assert f.read_text() == "x"
    with GARDE_VERITE, pytest.raises(RuntimeError):
        f.read_text()
    assert GARDE_VERITE.verite_open_count == avant + 1
    GARDE_VERITE.verite_ouvertes.clear()
