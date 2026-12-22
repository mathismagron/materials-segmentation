#!/bin/bash
#SBATCH --job-name=affinite-entrainer
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=02:55:00
#SBATCH --output=%x-%j.out
#SBATCH --error=%x-%j.err
# Entraînement sur scènes simulées, sans aucune donnée à copier.
# Depuis methode-affinite-contexte/ sur le noeud de calcul : sbatch cluster/entrainer_vulcan.sbatch
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?}"
test -f affinite_contexte/entrainement.py

module purge
module load python/3.13
source "${VENV_DIR:-${SLURM_SUBMIT_DIR}/.venv}/bin/activate"

export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-8}"
export PYTHONNOUSERSITE=1
export PYTHONPATH="${SLURM_SUBMIT_DIR}:${SLURM_SUBMIT_DIR}/../donnees"

NOM="${NOM:-affinite-${SLURM_JOB_ID:-local}}"
SORTIE="${SORTIE:-${SCRATCH}/affinite-contexte/${NOM}}"
mkdir -p "${SORTIE}"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

exec python -u -m affinite_contexte.entrainement \
    --sortie "${SORTIE}" \
    --minutes "${MINUTES:-165}" \
    --graine "${GRAINE:-1}" \
    "$@"
