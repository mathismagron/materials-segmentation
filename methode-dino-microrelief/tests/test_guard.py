"""Tests de la garde anti-fuite (audit hook + wrappers natifs + jeux fermes)."""

from __future__ import annotations

from pathlib import Path
import pytest

from dino_relief.guard import AUDIT_GUARD, assert_scene_allowed, is_forbidden_closed_path, is_verite_path


def test_forbidden_closed_paths() -> None:
    assert is_forbidden_closed_path("D:/materials-seg-data/martine/plate/mvps/d8/sfm.json") is not None
    assert is_forbidden_closed_path("martine/straw_hat/verite/d8/pose_00/materiau.png") is not None
    assert is_forbidden_closed_path("synthetic/seed_30001/image.exr") is not None
    assert is_forbidden_closed_path("synthetic/s30_30999/gt.ply") is not None
    # Les objets autorises passent
    assert is_forbidden_closed_path("martine/rock/mvps/d8/sfm.json") is None
    assert is_forbidden_closed_path("martine/sneakers/mvps/d4/sfm.json") is None
    assert is_forbidden_closed_path("synthetic-cluster/s03_croisement/mvps/d8/sfm.json") is None


def test_assert_scene_allowed() -> None:
    for bad in ("plate", "STRAW_HAT", "s30_30042"):
        with pytest.raises(RuntimeError):
            assert_scene_allowed(bad)
    assert_scene_allowed("rock")
    assert_scene_allowed("sneakers")
    assert_scene_allowed("moka_pot")


def test_audit_guard_blocks_verite_and_counts(tmp_path: Path) -> None:
    vdir = tmp_path / "verite"
    vdir.mkdir()
    secret = vdir / "materiau.png"
    secret.write_bytes(b"fake")

    # Hors garde : la lecture d'un chemin verite autorise (hors plate/straw_hat) est permise pour la notation
    assert is_verite_path(secret)
    assert secret.read_bytes() == b"fake"

    # Dans la garde : toute ouverture leve RuntimeError et incremente verite_open_count
    with pytest.raises(RuntimeError):
        with AUDIT_GUARD:
            open(secret, "rb")
    assert AUDIT_GUARD.verite_open_count >= 1

    # Meme si le code interne avale l'exception, __exit__ leve RuntimeError !
    with pytest.raises(RuntimeError):
        with AUDIT_GUARD:
            try:
                open(secret, "rb")
            except RuntimeError:
                pass

    # Apres sortie, un bloc propre remet le compteur a 0
    safe_file = tmp_path / "safe.txt"
    safe_file.write_text("ok", encoding="utf-8")
    with AUDIT_GUARD:
        assert safe_file.read_text(encoding="utf-8") == "ok"
        assert AUDIT_GUARD.verite_open_count == 0


def test_permanent_closed_block_even_outside_context(tmp_path: Path) -> None:
    # Ne pas creer de dossier `plate/` reel (sinon le teardown pytest est lui-meme bloque par la garde!)
    with pytest.raises(RuntimeError):
        open(tmp_path / "plate" / "anything.txt", "rb")
    with pytest.raises(RuntimeError):
        open(tmp_path / "straw_hat" / "anything.txt", "rb")
    with pytest.raises(RuntimeError):
        open(tmp_path / "seed_30042" / "anything.txt", "rb")
