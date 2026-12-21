#!/bin/bash
#SBATCH --job-name=matseg-e085-d8
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=02:00:00
#SBATCH --output=slurm-%x-%j.out
# Lance le protocole complet E085 (d8 V=1/8 + recoloration P1 + coherence 3D P7) sur Vulcan (hors ligne).
# Soumettre depuis methode-ajustement-physique/ : sbatch cluster/e080_vulcan.sbatch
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

SORTIE="${SORTIE:-runs/E085/${SLURM_JOB_ID:-local}}"
CACHE_DIR="${CACHE_DIR:-${SLURM_TMPDIR:-${SORTIE}}/cache_e085}"
mkdir -p "${SORTIE}" "${CACHE_DIR}"

echo "E085 d8 sur $(hostname), debut $(date -Is), donnees=${MATERIALS_SEG_DATA}, sortie=${SORTIE}"
nvidia-smi

python -u -m matseg.e080_fusion_regions tout \
    --sortie "${SORTIE}" \
    --vues 1 8 \
    --variantes A B C D \
    --device cuda \
    --cache-dir "${CACHE_DIR}" \
    "$@"

python -u -m matseg.e080_fusion_regions recoloration \
    --sortie "${SORTIE}" \
    --vues 8 \
    --variantes A B C D \
    --device cuda

python -u -m matseg.e080_fusion_regions coherence3d \
    --sortie "${SORTIE}" \
    --scenes moka_pot \
    --vues 8 \
    --variantes D \
    --cache-dir "${CACHE_DIR}" \
    --device cuda
