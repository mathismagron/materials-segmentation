"""Tests de conformite hors ligne des scripts SLURM Vulcan (`cluster/*.sbatch`)."""

from pathlib import Path

import pytest

RACINE_METHODE = Path(__file__).resolve().parents[1]
SCRIPTS = sorted((RACINE_METHODE / "cluster").glob("*.sbatch"))


def test_scripts_vulcan_presents():
    noms = {p.name for p in SCRIPTS}
    assert "e080_vulcan.sbatch" in noms
    assert "e085_sneakers_vulcan.sbatch" in noms
    assert (RACINE_METHODE / "cluster" / ".gitattributes").is_file()


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_conformite_vulcan_hors_ligne(script: Path):
    brut = script.read_bytes()
    assert b"\r\n" not in brut, f"CRLF interdit dans {script.name} (utiliser LF)"
    txt = brut.decode("utf-8")
    for requis in (
        "#!/bin/bash",
        "#SBATCH --account=aip-hervete",
        "#SBATCH --mem=",
        "#SBATCH --output=slurm-%x-%j.out",
        "module purge",
        "PYTHONNOUSERSITE=1",
        "HF_HUB_OFFLINE=1",
        "PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True",
        "python -u -m",
        "mkdir -p",
    ):
        assert requis in txt, f"{requis!r} absent de {script.name}"
    for interdit in ("uv run", "modal run", "rtree", "eigvalsh"):
        assert interdit not in txt, f"{interdit!r} interdit dans {script.name}"
