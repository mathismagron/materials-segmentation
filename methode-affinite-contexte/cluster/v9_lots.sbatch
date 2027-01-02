#!/bin/bash
#SBATCH --job-name=v9-lots
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=14
#SBATCH --mem=80G
#SBATCH --time=02:55:00
#SBATCH --array=0-3
#SBATCH --output=%x-%A_%a.out
# Ancien contre nouveau simulateur (E259 à E272) : mêmes graines, donc mêmes formes. 0 et 1 : loi d'avant, chaussures puis objets. 2 et 3 : matières mesurées et voisines. Une tâche coupée se relance telle quelle et saute ce qui est fait.
# Les graines 73000 à 73249 et 70000 à 70249 sont réservées à cet essai. Jamais tourné sous Slurm : commencer par --array=0 --time=00:20:00.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"; module purge; module load python/3.13; source "${VENV_DIR:-$PWD/.venv}/bin/activate"
export S="${S:-$SCRATCH/affinite-contexte/s}" HF_HUB_OFFLINE=1
i=${SLURM_ARRAY_TASK_ID:?}; N=(na nb ma mb); LOI_OPTIONS=""
[ "$i" -ge 2 ] || export GRAIN_ANCIEN=1
if [ "$i" -ge 2 ]; then LOI_OPTIONS="--mesuree --voisine"; fi
if [ $((i % 2)) = 0 ]; then LOI_OPTIONS="$LOI_OPTIONS --famille chaussure_vraie"; a=73000; else a=70000; fi
export LOI_OPTIONS
bash cluster/v8_vulcan.sh lot "${N[$i]}" v4+vrais $a $((a + 249))
bash cluster/v8_vulcan.sh avis "${N[$i]}"
