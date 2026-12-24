#!/bin/bash
#SBATCH --job-name=banc-finaliser
#SBATCH --account=aip-hervete
#SBATCH --cpus-per-task=16
#SBATCH --mem=96G
#SBATCH --time=4:00:00
#SBATCH --array=0-0
#SBATCH --output=journaux/%x_%A_%a.out
# Une scène de scenes.txt par tâche : format de MARTINE, bruit, vérité par pose, contrôles. Sans GPU.
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
scene=$(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" scenes.txt)
export MATERIALS_SEG_DATA="$PWD" MATSEG_BANC=synthetic
module load python/3.13
t0=$(date +%s)
cd code
.venv/bin/python -m banc.finaliser "$scene" --processus 16
.venv/bin/python -m banc.verifier "$scene" --poses 0 20 40 60 83 --controles somme cameras_et_verite
echo "$scene : finalisé et vérifié en $(( $(date +%s) - t0 )) s"
