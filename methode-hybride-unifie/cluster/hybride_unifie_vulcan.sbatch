#!/bin/bash
#SBATCH --job-name=hybride-unifie
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=01:30:00
#SBATCH --output=slurm-%x-%j.out
#SBATCH --error=slurm-%x-%j.err

# Script SLURM Vulcan hors ligne pour `hybride_unifie` (sans uv, sans rtree OOM, sans cuSOLVER eigvalsh).
# Lancer depuis `methode-hybride-unifie/` :
#   sbatch cluster/hybride_unifie_vulcan.sbatch runs/vulcan_m1

set -euo pipefail

if command -v module >/dev/null 2>&1; then
    module purge || true
    module load python/3.13 || true
fi

SUBMIT_DIR="${SLURM_SUBMIT_DIR:-$(pwd)}"
cd "$SUBMIT_DIR"

SORTIE="${1:-runs/vulcan_m1}"
CACHE_DIR="${2:-${SCRATCH:-runs}/hybride_unifie_cache}"

export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export PYTHONNOUSERSITE=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-8}"
export MATERIALS_SEG_DATA="${MATERIALS_SEG_DATA:-${SCRATCH:-$HOME}/materials-seg-data}"

if [ -f "${SUBMIT_DIR}/.venv/bin/activate" ]; then
    # shellcheck disable=SC1091
    source "${SUBMIT_DIR}/.venv/bin/activate"
fi

mkdir -p "$SORTIE" "$CACHE_DIR"

# 1. Extraction V=8 et V=1 sur GPU (Moller-Trumbore borne en memoire, ZERO rtree)
python -u -m hybride_unifie.cli extraire --cache-dir "$CACHE_DIR" --n-vues 8 --ray-backend gpu --avec-recoloration --avec-sneakers
python -u -m hybride_unifie.cli extraire --cache-dir "$CACHE_DIR" --n-vues 1 --ray-backend gpu --avec-recoloration --avec-sneakers

# 2. Calibration hors banc + prediction + notation exacte V=8 et V=1
exec python -u -m hybride_unifie.cli tout --cache-dir "$CACHE_DIR" --sortie "$SORTIE" --vues 8 1
