#!/bin/bash
#SBATCH --job-name=rr-train-l40s
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=06:00:00
#SBATCH --signal=B:USR1@120
#SBATCH --output=%x-%j.out
#SBATCH --error=%x-%j.err
# Entrainement RegionPhysGNN sur 1 L40S du cluster Vulcan (reprise auto + SIGUSR1).
# Soumettre depuis methode-reseau-regions/ : sbatch cluster/train_vulcan.sbatch
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?}"
test -f src/reseau_regions/entrainement.py

module purge
module load python/3.13

VENV_DIR="${VENV_DIR:-${SLURM_SUBMIT_DIR}/.venv}"
if [ -f "${VENV_DIR}/bin/activate" ]; then
    # shellcheck disable=SC1091
    source "${VENV_DIR}/bin/activate"
fi

export HF_HUB_OFFLINE=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-8}"
export PYTHONNOUSERSITE=1
export MATERIALS_SEG_DATA="${MATERIALS_SEG_DATA:-${SCRATCH}/materials-seg-data}"

RUN_NAME="${RUN_NAME:-rr-l40s-seed42}"
OUT_DIR="${OUT_DIR:-${SCRATCH}/reseau-regions-runs/${RUN_NAME}}"
STEPS="${STEPS:-12000}"
GRAPHS_PER_STEP="${GRAPHS_PER_STEP:-4}"
LR="${LR:-4e-4}"
SEED="${SEED:-42}"
MAX_MINUTES="${MAX_MINUTES:-345}"

mkdir -p "${OUT_DIR}"
echo "Noeud=$(hostname) Job=${SLURM_JOB_ID:-local} Run=${RUN_NAME} Out=${OUT_DIR}"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

exec python -u -m reseau_regions entrainer \
    --out-dir "${OUT_DIR}" \
    --steps "${STEPS}" \
    --graphs-per-step "${GRAPHS_PER_STEP}" \
    --lr "${LR}" \
    --seed "${SEED}" \
    --device cuda \
    --max-minutes "${MAX_MINUTES}" \
    --eval-every 250 \
    "$@"
