#!/usr/bin/env bash
#SBATCH --job-name=dino-relief-duel
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=03:00:00
#SBATCH --signal=B:USR1@120
#SBATCH --output=runs/slurm-duel-%j.out

set -euo pipefail

export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export HF_HOME="${SCRATCH}/hf_cache"
export TORCH_HOME="${SCRATCH}/torch_cache"
export MATERIALS_SEG_DATA="${SCRATCH}/materials-seg-data"
export PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True"
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-8}"

module load python/3.13 cuda/12.6
source "${SLURM_SUBMIT_DIR}/.venv/bin/activate"

cd "${SLURM_SUBMIT_DIR}"
exec python -m dino_relief.train_duel "$@"
