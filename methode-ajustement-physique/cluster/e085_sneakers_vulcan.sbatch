#!/bin/bash
#SBATCH --job-name=matseg-e085-d4-relief
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=02:00:00
#SBATCH --output=slurm-%x-%j.out
# Lance la calibration appariee rock --micro-pentes + evaluation sneakers d4 + coherence 3D P7 sur Vulcan (hors ligne).
# Soumettre depuis methode-ajustement-physique/ : sbatch cluster/e085_sneakers_vulcan.sbatch
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?}"
test -f matseg/e080_fusion_regions.py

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

SORTIE="${SORTIE:-runs/E085_d4/${SLURM_JOB_ID:-local}}"
CACHE_DIR="${CACHE_DIR:-${SLURM_TMPDIR:-${SORTIE}}/cache_e085_d4}"
mkdir -p "${SORTIE}" "${CACHE_DIR}"

echo "E085 d4 micro-relief sur $(hostname), debut $(date -Is), donnees=${MATERIALS_SEG_DATA}, sortie=${SORTIE}"
nvidia-smi

python -u -m matseg.e080_fusion_regions calibrer \
    --sortie "${SORTIE}" \
    --vues 8 \
    --variantes A B C D \
    --micro-pentes \
    --cache-dir "${CACHE_DIR}" \
    --device cuda

python -u -m matseg.e080_fusion_regions predire \
    --sortie "${SORTIE}" \
    --scenes rock sneakers \
    --vues 8 \
    --variantes A B C D \
    --micro-pentes \
    --cache-dir "${CACHE_DIR}" \
    --device cuda

python -u -m matseg.e080_fusion_regions noter \
    --sortie "${SORTIE}" \
    --vues 8 \
    --variantes A B C D

python -u -m matseg.e080_fusion_regions coherence3d \
    --sortie "${SORTIE}" \
    --scenes sneakers \
    --vues 8 \
    --variantes A \
    --cache-dir "${CACHE_DIR}" \
    --device cuda
