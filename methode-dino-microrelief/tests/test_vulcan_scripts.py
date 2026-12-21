"""Audit statique automatique de conformite Vulcan sur tous les scripts `cluster/*.sbatch` et `cluster/*.sh`."""

from __future__ import annotations

from pathlib import Path

CLUSTER_DIR = Path(__file__).resolve().parents[1] / "cluster"


def test_all_vulcan_sbatch_scripts_are_self_contained_and_compliant() -> None:
    sbatch_files = sorted(CLUSTER_DIR.glob("*.sbatch"))
    assert len(sbatch_files) >= 4
    for p in sbatch_files:
        raw = p.read_bytes()
        assert b"\r\n" not in raw, f"{p.name}: fin de ligne CRLF interdite sous Slurm Linux"
        txt = raw.decode("utf-8")
        # Directives Slurm obligatoires (docs/cluster.md)
        assert "#SBATCH --account=aip-hervete" in txt, f"{p.name}: compte aip-hervete manquant"
        assert "#SBATCH --mem=" in txt, f"{p.name}: --mem manquant"
        assert "#SBATCH --output=slurm-%x-%j.out" in txt, f"{p.name}: --output standard manquant"
        # Environnement propre hors-ligne strict
        assert "set -euo pipefail" in txt, f"{p.name}: set -euo pipefail manquant"
        assert "module purge" in txt, f"{p.name}: module purge manquant"
        assert "module load python/3.13" in txt, f"{p.name}: module load python/3.13 manquant"
        assert "PYTHONNOUSERSITE=1" in txt, f"{p.name}: PYTHONNOUSERSITE=1 manquant"
        assert "HF_HUB_OFFLINE=1" in txt, f"{p.name}: HF_HUB_OFFLINE=1 manquant"
        assert 'PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True"' in txt, f"{p.name}: expandable_segments manquant"
        assert ".venv/bin/activate" in txt, f"{p.name}: activation .venv manquante"
        assert "python -u -m " in txt, f"{p.name}: logs Python non tamponnes (-u) recommandes sur Slurm"
        # Interdictions strictes sur noeuds de calcul Vulcan
        assert "uv run" not in txt, f"{p.name}: uv run interdit sur noeud de calcul hors-ligne"
        assert "modal run" not in txt, f"{p.name}: dependance Modal interdite dans un script Vulcan hors-ligne"
        assert "eigvalsh" not in txt or "ni cuSOLVER eigvalsh" in txt or "zero eigvalsh" in txt
        assert "D:\\" not in txt and "C:\\" not in txt, f"{p.name}: chemin Windows code en dur"


def test_phase4_vulcan_is_end_to_end_self_contained_offline() -> None:
    p4 = CLUSTER_DIR / "phase4_vulcan.sbatch"
    assert p4.exists()
    txt = p4.read_text(encoding="utf-8")
    assert "dino_relief.cli extract-phase4" in txt
    assert "dino_relief.train_duel" in txt
    assert "dino_relief.zeroshot_local" in txt
    assert "dino_relief.cli eval-phase3" in txt
    assert "dino_relief.cli eval-3d-consistency" in txt


def test_login_weight_download_script_is_self_contained() -> None:
    dl = CLUSTER_DIR / "download_weights_login.sh"
    assert dl.exists()
    raw = dl.read_bytes()
    assert b"\r\n" not in raw, "download_weights_login.sh: fin de ligne CRLF interdite sous Linux"
    txt = raw.decode("utf-8")
    assert "module purge" in txt
    assert "module load python/3.13" in txt
    assert "PYTHONNOUSERSITE=1" in txt
    assert ".venv/bin/activate" in txt
    assert "python -u -" in txt
    assert "vit_base_patch14_reg4_dinov2.lvd142m" in txt
