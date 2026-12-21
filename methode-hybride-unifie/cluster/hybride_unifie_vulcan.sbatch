#!/bin/bash
#SBATCH --job-name=hybride-unifie
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=03:00:00
#SBATCH --output=slurm-%x-%j.out
#SBATCH --error=slurm-%x-%j.err

# Script SLURM Vulcan 100 % hors-ligne pour le Champion Grand Unifie (`hybride_unifie`).
# Execution Python directe dans .venv sans gestionnaire externe, sans rtree OOM et sans cuSOLVER eigvalsh.
# Pre-requis unique sur le noeud de connexion (Internet) :
#   bash cluster/download_weights_login.sh
# Lancement depuis `methode-hybride-unifie/` :
#   sbatch cluster/hybride_unifie_vulcan.sbatch runs/vulcan_champion

set -euo pipefail

if command -v module >/dev/null 2>&1; then
    module purge || true
    module load python/3.13 || true
fi

SUBMIT_DIR="${SLURM_SUBMIT_DIR:-$(pwd)}"
cd "$SUBMIT_DIR"

SORTIE="${1:-runs/vulcan_champion}"
CACHE_M1="${2:-${SCRATCH:-runs}/hybride_unifie_m1_cache}"
CACHE_GNN="${3:-${SCRATCH:-runs}/hybride_unifie_gnn_cache}"
GNN_CKPT="${4:-runs/gnn_v45/best.pt}"
MICRO_DIR="${5:-runs/micro_v16}"

export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export HF_HOME="${HF_HOME:-${SCRATCH:-$HOME}/hf_cache}"
export TORCH_HOME="${TORCH_HOME:-${SCRATCH:-$HOME}/torch_cache}"
export PYTHONNOUSERSITE=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-8}"
export MATERIALS_SEG_DATA="${MATERIALS_SEG_DATA:-${SCRATCH:-$HOME}/materials-seg-data}"

if [ -f "${SUBMIT_DIR}/.venv/bin/activate" ]; then
    # shellcheck disable=SC1091
    source "${SUBMIT_DIR}/.venv/bin/activate"
fi

mkdir -p "$SORTIE" "$CACHE_M1" "$CACHE_GNN"

# 1. Caches surfels M1 (V=8 et V=1, lancer de rayons GPU Moller-Trumbore sans rtree)
python -u -m hybride_unifie.cli extraire --cache-dir "$CACHE_M1" --n-vues 8 --ray-backend gpu --avec-recoloration
python -u -m hybride_unifie.cli extraire --cache-dir "$CACHE_M1" --n-vues 1 --ray-backend gpu --avec-recoloration

# 2. Caches GNN 1,4 mm + entrainement GPU si poids absents (zero lecture de banc-synthese ni verite/)
if [ ! -f "${CACHE_GNN}/index_caches.json" ]; then
    python -u -m hybride_unifie.cli extraire-gnn --cache-dir "$CACHE_GNN" --vues 8 1 --modes geo_albedo geo --taille-mm-d8 1.4
fi

if [ ! -f "$GNN_CKPT" ]; then
    GNN_OUT="$(dirname "$GNN_CKPT")"
    mkdir -p "$GNN_OUT"
    python -u -c "from pathlib import Path; from hybride_unifie.gnn.entrainement import entrainer_modele; entrainer_modele(out_dir=Path('${GNN_OUT}'), steps=7500, graphs_per_step=4, lr=3e-4, seed=205, device_str='cuda', amp=True, max_minutes=55.0, eval_every=500, resume=True)"
fi

# 3. Chaine Champion Grand Unifie complete : V=8 + V=1 + recolorations iso & non-iso 3x + sneakers d4 micro-relief
exec python -u -m hybride_unifie.cli champion \
    --cache-m1 "$CACHE_M1" \
    --cache-gnn "$CACHE_GNN" \
    --gnn-ckpt "$GNN_CKPT" \
    --micro-dir "$MICRO_DIR" \
    --sortie "$SORTIE" \
    --device cuda \
    --ray-backend gpu
