#!/bin/bash
#SBATCH --job-name=v8-lots
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=14
#SBATCH --mem=80G
#SBATCH --time=02:55:00
#SBATCH --array=0-3
#SBATCH --output=%x-%A_%a.out
# Un lot par tâche, 400 scènes sous deux appareils, puis leurs avis. Mesuré sur une L40S : 570 à 740 scènes par heure, avis compris en moins de deux heures. Une tâche coupée se relance telle quelle et saute ce qui est fait. LOI change toutes les quatre tâches.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"; module purge; module load python/3.13; source "${VENV_DIR:-$PWD/.venv}/bin/activate"
export S="${S:-$SCRATCH/affinite-contexte/s}" HF_HUB_OFFLINE=1
i=${SLURM_ARRAY_TASK_ID:?}; lois=(v4+vrais v4 v4+vrais v4-chaussures); d=$((200000 + 400 * i))
bash cluster/v8_vulcan.sh lot "w$i" "${lois[$((i % 4))]}" $d $((d + 399))
bash cluster/v8_vulcan.sh avis "w$i"
