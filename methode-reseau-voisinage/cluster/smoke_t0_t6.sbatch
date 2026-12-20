#!/bin/bash
#SBATCH --job-name=rv-smoke-t0-t6
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=02:30:00
#SBATCH --output=%x-%j.out
#SBATCH --error=%x-%j.err

# Smoke test complet T0 a T6 (1 L40S, < 2h30) avant tout entrainement long.
# Pre-requis sur le noeud de connexion :
#   bash methode-reseau-voisinage/cluster/prepare_vulcan.sh

set -euo pipefail

REPO_ROOT="${SLURM_SUBMIT_DIR}"
if [[ -d "${REPO_ROOT}/methode-reseau-voisinage" ]]; then
    METHOD_DIR="${REPO_ROOT}/methode-reseau-voisinage"
else
    METHOD_DIR="${REPO_ROOT}"
fi

export MATERIALS_SEG_DATA="${MATERIALS_SEG_DATA:-${SCRATCH}/materials-seg-data}"
export VENV_DIR="${VENV_DIR:-${HOME}/venvs/reseau-voisinage}"
export RUN_DIR="${SCRATCH}/reseau-voisinage-runs/smoke-${SLURM_JOB_ID}"
export HF_HUB_OFFLINE=1
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

mkdir -p "${RUN_DIR}"

module purge
module load python/3.13 libspatialindex
source "${VENV_DIR}/bin/activate"

echo "Noeud : $(hostname) | Date : $(date -Iseconds)"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

cd "${METHOD_DIR}"

echo "=== T0 (CPU) ==="
python -m reseau_voisinage smoke-t0 --out "${RUN_DIR}/t0.json"

echo "=== T4 (CPU) ==="
python -m reseau_voisinage smoke-t4 --out "${RUN_DIR}/t4.json"

echo "=== Debit F2 + T1 / T2 / T3 sur L40S (AMP bf16, ~40 min pour 4000 pas = 64k chartes) ==="
SMOKE_RC=0
python -m reseau_voisinage smoke-gpu \
    --device cuda \
    --steps 4000 \
    --batch-size 16 \
    --lr 5e-4 \
    --eval-batches 32 \
    --amp \
    --max-minutes 75 \
    --seed 42 \
    --out-dir "${RUN_DIR}/smoke_gpu" || SMOKE_RC=$?

CKPT_T6="${RUN_DIR}/smoke_gpu/checkpoint_best.pt"
if [[ ! -f "${CKPT_T6}" ]]; then
    CKPT_T6="${RUN_DIR}/smoke_gpu/checkpoint_last.pt"
fi

echo "=== T6 dry-run et eval-scene reels MARTINE (rock d8, plate d8) ==="
python -m reseau_voisinage dry-run \
    --jeu martine \
    --objet rock \
    --tier d8 \
    --checkpoint "${CKPT_T6}" \
    --out "${RUN_DIR}/t6_rock.json"

python -m reseau_voisinage dry-run \
    --jeu martine \
    --objet plate \
    --tier d8 \
    --checkpoint "${CKPT_T6}" \
    --out "${RUN_DIR}/t6_plate.json"

python -m reseau_voisinage eval-scene \
    --jeu martine \
    --objet rock \
    --tier d8 \
    --n-views 3 \
    --device cuda \
    --amp \
    --no-gt \
    --checkpoint "${CKPT_T6}" \
    --out-dir "${RUN_DIR}/t6_eval"

python -m reseau_voisinage eval-scene \
    --jeu martine \
    --objet plate \
    --tier d8 \
    --n-views 3 \
    --device cuda \
    --amp \
    --no-gt \
    --checkpoint "${CKPT_T6}" \
    --out-dir "${RUN_DIR}/t6_eval"

echo "Smoke test termine (code smoke-gpu=${SMOKE_RC}). Sorties dans : ${RUN_DIR}"
exit "${SMOKE_RC}"
