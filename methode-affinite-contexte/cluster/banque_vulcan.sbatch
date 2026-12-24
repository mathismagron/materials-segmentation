#!/bin/bash
#SBATCH --job-name=affinite-banque
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=00:59:00
#SBATCH --array=0-15
#SBATCH --output=%x-%A_%a.out
#SBATCH --error=%x-%A_%a.err
# Décors tirés de vrais modèles 3D, sur processeur : seize tâches de quatre coeurs. Les modèles sont déjà dans $SCRATCH, copiés
# depuis le noeud de connexion (VULCAN.md, étape 2). Le calcul n'utilise pas le GPU. Il est demandé parce que Vulcan n'a que
# deux noeuds sans GPU : retirer la ligne gres si ceux-ci sont libres.
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?}"
test -f affinite_contexte/maillages.py
module purge
module load python/3.13
source "${VENV_DIR:-${SLURM_SUBMIT_DIR}/.venv}/bin/activate"
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-4}" PYTHONNOUSERSITE=1
export PYTHONPATH="${SLURM_SUBMIT_DIR}:${SLURM_SUBMIT_DIR}/../donnees"
BASE="${SCRATCH}/affinite-contexte"
python -m affinite_contexte.maillages fabriquer "${BASE}/glb" "${BASE}/decors" \
    --tailles "${TAILLES:-176:2,176q4:1,320:1}" --part "${SLURM_ARRAY_TASK_ID}/${SLURM_ARRAY_TASK_COUNT}"
