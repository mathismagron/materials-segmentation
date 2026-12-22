#!/bin/bash
#SBATCH --job-name=affinite-predire
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=01:00:00
#SBATCH --output=%x-%j.out
#SBATCH --error=%x-%j.err
# Prédiction sur des caches déjà extraits (runs/caches), sans aucun dossier verite/ sur le cluster.
# Usage : POIDS=runs/final/dernier.pt sbatch cluster/predire_vulcan.sbatch
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?}"
test -f affinite_contexte/prediction.py

module purge
module load python/3.13
source "${VENV_DIR:-${SLURM_SUBMIT_DIR}/.venv}/bin/activate"

export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-8}"
export PYTHONNOUSERSITE=1
export PYTHONPATH="${SLURM_SUBMIT_DIR}:${SLURM_SUBMIT_DIR}/../donnees"

exec python -u -m affinite_contexte.prediction \
    --poids "${POIDS:?}" \
    --caches "${CACHES:-runs/caches}" \
    --sortie "${SORTIE:-runs/vulcan/pred}" \
    --porte "${PORTE:-complet}" \
    "$@"
