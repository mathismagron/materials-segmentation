#!/bin/bash
#SBATCH --job-name=rr-eval-l40s
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=02:00:00
#SBATCH --output=%x-%j.out
#SBATCH --error=%x-%j.err
# Extraction caches (sans rtree) + calibration hors banc + evaluation gelee sur Vulcan L40S.
# Soumettre depuis methode-reseau-regions/ : CKPT=... sbatch cluster/eval_vulcan.sbatch
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?}"
test -f src/reseau_regions/cli.py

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

CKPT="${CKPT:?Definir CKPT=/chemin/vers/best.pt}"
CACHE_DIR="${CACHE_DIR:-${SCRATCH}/reseau-regions-caches}"
OUT_DIR="${OUT_DIR:-${SCRATCH}/reseau-regions-eval/${SLURM_JOB_ID:-local}}"
mkdir -p "${CACHE_DIR}" "${OUT_DIR}"

echo "Evaluation Vulcan sur $(hostname), donnees=${MATERIALS_SEG_DATA}, ckpt=${CKPT}"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

python -u -m reseau_regions extraire-caches --cache-dir "${CACHE_DIR}" --vues 8 1 --modes geo geo_albedo --sneakers
exec python -u -m reseau_regions evaluer \
    --ckpt "${CKPT}" \
    --cache-dir "${CACHE_DIR}" \
    --out-dir "${OUT_DIR}" \
    --vues 8 1 \
    --modes geo_albedo geo \
    --poids-varpro 0.0 0.35 \
    --device cuda \
    --sneakers \
    "$@"
