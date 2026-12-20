#!/bin/bash
#SBATCH --job-name=rv-train-v1
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=12
#SBATCH --mem=64G
#SBATCH --time=12:00:00
#SBATCH --signal=B:USR1@120
#SBATCH --output=%x-%j.out
#SBATCH --error=%x-%j.err

# Entrainement V1 (1 membre Shared-PyrStencil-Multicut) sur 1 L40S.
# Reprenable automatiquement via RUN_NAME sur $SCRATCH.
#
# Usage :
#   sbatch methode-reseau-voisinage/cluster/train_v1.sbatch
#   RUN_NAME=v1-seed42 SEED=42 sbatch methode-reseau-voisinage/cluster/train_v1.sbatch

set -euo pipefail

REPO_ROOT="${SLURM_SUBMIT_DIR}"
if [[ -d "${REPO_ROOT}/methode-reseau-voisinage" ]]; then
    METHOD_DIR="${REPO_ROOT}/methode-reseau-voisinage"
else
    METHOD_DIR="${REPO_ROOT}"
fi

SEED="${SEED:-42}"
RUN_NAME="${RUN_NAME:-v1-seed${SEED}-60k}"
TOTAL_STEPS="${TOTAL_STEPS:-60000}"
BATCH_SIZE="${BATCH_SIZE:-16}"
LR="${LR:-3e-4}"
CHECKPOINT_EVERY="${CHECKPOINT_EVERY:-2000}"
EVAL_EVERY="${EVAL_EVERY:-2000}"
EVAL_BATCHES="${EVAL_BATCHES:-24}"

export MATERIALS_SEG_DATA="${MATERIALS_SEG_DATA:-${SCRATCH}/materials-seg-data}"
export VENV_DIR="${VENV_DIR:-${HOME}/venvs/reseau-voisinage}"
export RUN_DIR="${SCRATCH}/reseau-voisinage-runs/${RUN_NAME}"
export HF_HUB_OFFLINE=1
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

mkdir -p "${RUN_DIR}"

module purge
module load python/3.13
source "${VENV_DIR}/bin/activate"

echo "Noeud : $(hostname) | Job : ${SLURM_JOB_ID} | Run : ${RUN_NAME} | Seed : ${SEED}"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

cd "${METHOD_DIR}"

# exec remplace bash par python afin que SIGUSR1/SIGTERM atteigne directement le gestionnaire Python
exec python -m reseau_voisinage train \
    --device cuda \
    --steps "${TOTAL_STEPS}" \
    --batch-size "${BATCH_SIZE}" \
    --lr "${LR}" \
    --seed "${SEED}" \
    --amp \
    --max-minutes 700 \
    --checkpoint-every "${CHECKPOINT_EVERY}" \
    --eval-every "${EVAL_EVERY}" \
    --eval-batches "${EVAL_BATCHES}" \
    --resume auto \
    --out-dir "${RUN_DIR}"
