#!/bin/bash
#SBATCH --job-name=surf-nbrdf
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=02:30:00
#SBATCH --output=slurm-%x-%j.out
#SBATCH --error=slurm-%x-%j.err

# Script SLURM Vulcan pour `Coarsened-SurfNBRDF` (sans rtree OOM, sans cuSOLVER eigvalsh, hors ligne).
# Prerequis sur noeud de connexion : `uv sync --python 3.13` dans `methode-champ-neuronal-brdf/`.
# Lancer depuis `methode-champ-neuronal-brdf/` :
#   sbatch cluster/surf_nbrdf_vulcan.sbatch runs/vulcan_v8 8

set -euo pipefail

if command -v module >/dev/null 2>&1; then
    module purge || true
    module load python/3.13 || true
fi

SUBMIT_DIR="${SLURM_SUBMIT_DIR:-$(pwd)}"
cd "$SUBMIT_DIR"

SORTIE="${1:-runs/vulcan_v8}"
N_VUES="${2:-8}"
CACHE_DIR="${3:-${SCRATCH:-runs}/surf_nbrdf_cache}"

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

echo "[vulcan] noeud=$(hostname) gpu=$(nvidia-smi --query-gpu=name --format=csv,noheader) python=$(which python) data=$MATERIALS_SEG_DATA"

# 1. Extraction des caches sur GPU (Moller-Trumbore par lots borne en memoire, ZERO rtree)
python -u -m surf_nbrdf.cli extraire \
    --cache-dir "$CACHE_DIR" \
    --n-vues "$N_VUES" \
    --ray-backend gpu \
    --avec-recoloration

# 2. Calibration strictement hors banc (`rock`, spheres, coupons nuls analytiques)
python -u -m surf_nbrdf.cli calibrer \
    --cache-dir "$CACHE_DIR" \
    --sortie "$SORTIE" \
    --n-vues "$N_VUES" \
    --device cuda

# 3. Prediction gelee sous GARDE_VERITE (`verite_open_count == 0`)
python -u -m surf_nbrdf.cli predire \
    --cache-dir "$CACHE_DIR" \
    --sortie "$SORTIE" \
    --n-vues "$N_VUES" \
    --device cuda

# 4. Notation exacte via `donnees.evaluation` (sans filtre `purete`)
exec python -u -m surf_nbrdf.cli noter \
    --sortie "$SORTIE" \
    --n-vues "$N_VUES"
