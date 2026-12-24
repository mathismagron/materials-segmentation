#!/bin/bash
#SBATCH --job-name=banc
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=3:00:00
#SBATCH --array=0-0
#SBATCH --output=journaux/%x_%A_%a.out
# Une ligne de taches.txt par tâche du tableau : scène, première pose, dernière pose, version de Blender.
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
read -r scene debut fin version < <(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" taches.txt)
if [ "$version" = "4.2" ]; then
    module load blender/4.2.8
    BLENDER=blender
else
    BLENDER="${BLENDER52:-$HOME/blender-5.2.6-linux-x64/blender}"
fi
echo "$scene poses $debut-$fin sur $(hostname), $(nvidia-smi --query-gpu=name,driver_version --format=csv,noheader)"
echo "$("$BLENDER" -b --factory-startup --version | head -1), début $(date -Is)"
t0=$(date +%s)
"$BLENDER" -b --factory-startup --python-exit-code 1 -P code/blender/rendre.py -- \
    "$PWD/synthetic/$scene/verite" --gpu --poses $(seq -s ' ' "$debut" "$fin")
echo "$scene $debut-$fin : rendu en $(( $(date +%s) - t0 )) s, fin $(date -Is)"
