#!/usr/bin/env bash
#SBATCH --job-name=dino-relief-duel
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=03:00:00
#SBATCH --signal=B:USR1@120
#SBATCH --output=slurm-%x-%j.out

set -euo pipefail

module purge
module load python/3.13 cuda/12.6

export PYTHONNOUSERSITE=1
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export HF_HOME="${SCRATCH}/hf_cache"
export TORCH_HOME="${SCRATCH}/torch_cache"
export MATERIALS_SEG_DATA="${SCRATCH}/materials-seg-data"
export PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True"
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-8}"

cd "${SLURM_SUBMIT_DIR}"
mkdir -p runs
source "${SLURM_SUBMIT_DIR}/.venv/bin/activate"

exec python -u -m dino_relief.train_duel "$@"
