#!/bin/bash
#SBATCH --job-name=affinite-simulateur
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=12
#SBATCH --mem=80G
#SBATCH --time=01:30:00
#SBATCH --array=0-14
#SBATCH --output=%x-%A_%a.out
#SBATCH --error=%x-%A_%a.err
# Scènes du nouveau simulateur (SIMULATEUR.md) : chaque tâche en fabrique PAR (2 000) à la suite de DEBUT, donc 30 000 pour quinze tâches.
# Une tâche coupée se relance telle quelle : elle saute les scènes déjà faites. Les modèles 3D, les scans et les textures sont copiés d'avance dans
# $SCRATCH/affinite-contexte/s depuis le noeud de connexion, et la banque de tuiles construite une fois (VULCAN.md).
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?}"
test -f labo/sim2/produire.py
module purge
module load python/3.13
source "${VENV_DIR:-${SLURM_SUBMIT_DIR}/.venv}/bin/activate"
BASE="${SCRATCH}/affinite-contexte/s"
export SIM2="${BASE}" TEXTURES="${BASE}/textures" PYTHONNOUSERSITE=1 OMP_NUM_THREADS=1
export PYTHONPATH="${SLURM_SUBMIT_DIR}:${SLURM_SUBMIT_DIR}/../donnees"
export OPTIX_CACHE_PATH="${SLURM_TMPDIR:-/tmp}/optix"
PAR="${PAR:-2000}"
A=$(( ${DEBUT:-100000} + SLURM_ARRAY_TASK_ID * PAR ))
python -m labo.sim2.produire "${SORTIE:-${BASE}/lot}/$(printf %03d "${SLURM_ARRAY_TASK_ID}")" --racine "${BASE}" --graines "${A}-$(( A + PAR - 1 ))" --refs "${REFS:-2}" --coeurs 11
