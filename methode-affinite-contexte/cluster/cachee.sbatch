#!/bin/bash
#SBATCH --job-name=cachee
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=80G
#SBATCH --time=02:55:00
#SBATCH --array=0-1
#SBATCH --output=%x-%A_%a.out
# La lampe cachée (E261). Tâche 0 : le réseau. Tâche 1 : le témoin « forme seule ». OBJETS : objets de MARTINE non annotés, séparés par des virgules. CONTROLE : deux autres, jamais appris.
# Les photos doivent être préparées avant (`labo.cachee preparer`, une minute par objet, sur un noeud de calcul : il faut OptiX).
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"; module purge; module load python/3.13; source "${VENV_DIR:-$PWD/.venv}/bin/activate"
export S="${S:-$SCRATCH/affinite-contexte/s}" PYTHONPATH=.:../donnees
n=(reseau forme); o=("" "--forme"); i=${SLURM_ARRAY_TASK_ID:?}
python -m labo.cachee apprendre "$S/cachee/${n[$i]}.pt" --donnees "$S/cachee/photos" --objets "${OBJETS:?}" --controle "${CONTROLE:?}" --pas "${PAS:-20000}" ${o[$i]}
