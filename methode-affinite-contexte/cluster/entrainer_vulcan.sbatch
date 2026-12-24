#!/bin/bash
#SBATCH --job-name=affinite-entrainer
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=02:59:00
#SBATCH --array=1-1%1
#SBATCH --output=%x-%A_%a.out
#SBATCH --error=%x-%A_%a.err
# Entraînement sur scènes simulées, sans aucune donnée à copier. MINUTES est la durée totale, découpée en tâches de
# moins de trois heures qui se suivent (`--array=1-N%1`) : chacune reprend l'état laissé par la précédente.
# Une tâche en trop se termine aussitôt. Avec plusieurs GPU, chacun tire ses scènes et les gradients sont moyennés.
# Première tâche, depuis methode-affinite-contexte/. Caler le résultat avant de lancer la suite avec `--array=1-4%1`
# (README.md, « Entraînement long sur Vulcan ») :
#   NOM=v01 MINUTES=720 sbatch --array=1-1 --gres=gpu:l40s:4 --cpus-per-task=16 --mem=128G \
#       cluster/entrainer_vulcan.sbatch --depart runs/<depart>/poids.pt --rejeu 8 --regions 0.5
# NOM est obligatoire pour prolonger un entraînement avec une autre soumission.
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?}"
test -f affinite_contexte/entrainement.py

module purge
module load python/3.13
source "${VENV_DIR:-${SLURM_SUBMIT_DIR}/.venv}/bin/activate"

GPUS="${SLURM_GPUS_ON_NODE:-1}"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export OMP_NUM_THREADS="$(( ${SLURM_CPUS_PER_TASK:-8} / GPUS ))"
export PYTHONNOUSERSITE=1
export PYTHONPATH="${SLURM_SUBMIT_DIR}:${SLURM_SUBMIT_DIR}/../donnees"

NOM="${NOM:-affinite-${SLURM_ARRAY_JOB_ID:-${SLURM_JOB_ID:-local}}}"
SORTIE="${SORTIE:-${SCRATCH}/affinite-contexte/${NOM}}"
mkdir -p "${SORTIE}"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

exec torchrun --standalone --nproc_per_node="${GPUS}" -m affinite_contexte.entrainement \
    --sortie "${SORTIE}" \
    --minutes "${MINUTES:-165}" \
    --arret 165 \
    --eval_toutes 20 \
    --graine "${GRAINE:-1}" \
    "$@"
