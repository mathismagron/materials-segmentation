#!/bin/bash
#SBATCH --job-name=surf-nbrdf
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=02:30:00
#SBATCH --output=runs/logs/surf_nbrdf_%j.out
#SBATCH --error=runs/logs/surf_nbrdf_%j.err

# Script SLURM Vulcan pour `Coarsened-SurfNBRDF` (sans rtree OOM, sans cuSOLVER eigvalsh).
# Lancer depuis `methode-champ-neuronal-brdf/` :
#   mkdir -p runs/logs && sbatch cluster/surf_nbrdf_vulcan.sbatch runs/vulcan_v8 8

set -euo pipefail

# Environnement propre sur Vulcan (evite les collisions de paquets utilisateur / modules)
if command -v module >/dev/null 2>&1; then
    module purge || true
fi

SORTIE="${1:-runs/vulcan_v8}"
N_VUES="${2:-8}"
CACHE_DIR="${3:-${SCRATCH:-runs}/surf_nbrdf_cache}"

export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export PYTHONNOUSERSITE=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-8}"
export MATERIALS_SEG_DATA="${MATERIALS_SEG_DATA:-${SCRATCH:-$HOME}/materials-seg-data}"

mkdir -p "$SORTIE" "$CACHE_DIR" runs/logs

echo "[vulcan] noeud=$(hostname) gpu=$(nvidia-smi --query-gpu=name --format=csv,noheader) data=$MATERIALS_SEG_DATA"

# 1. Extraction des caches sur GPU (Moller-Trumbore par lots borne en memoire, ZERO rtree)
uv run python -m surf_nbrdf.cli extraire \
    --cache-dir "$CACHE_DIR" \
    --n-vues "$N_VUES" \
    --ray-backend gpu \
    --avec-recoloration

# 2. Calibration strictement hors banc (`rock`, spheres, coupons nuls analytiques)
uv run python -m surf_nbrdf.cli calibrer \
    --cache-dir "$CACHE_DIR" \
    --sortie "$SORTIE" \
    --n-vues "$N_VUES" \
    --device cuda

# 3. Prediction gelee sous GARDE_VERITE (`verite_open_count == 0`)
uv run python -m surf_nbrdf.cli predire \
    --cache-dir "$CACHE_DIR" \
    --sortie "$SORTIE" \
    --n-vues "$N_VUES" \
    --device cuda

# 4. Notation exacte via `donnees.evaluation` (sans filtre `purete`)
exec uv run python -m surf_nbrdf.cli noter \
    --sortie "$SORTIE" \
    --n-vues "$N_VUES"
