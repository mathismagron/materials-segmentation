#!/bin/bash
#SBATCH --job-name=banc
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=3:00:00
#SBATCH --array=0-11
#SBATCH --output=journaux/%x_%A_%a.out
# Une scène par tâche du tableau, sur une L40S. À lancer depuis le dossier de l'archive : sbatch rendre.sbatch
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
scene=$(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" scenes.txt)
module load blender/4.2.8
echo "$scene sur $(hostname), GPU $(nvidia-smi --query-gpu=name --format=csv,noheader), début $(date -Is)"
debut=$(date +%s)
blender -b --factory-startup --python-exit-code 1 -P rendre.py -- "$PWD/$scene/verite" --gpu
echo "$scene : rendu en $(( $(date +%s) - debut )) s, fin $(date -Is)"
tar -cf "$scene.tar" -C "$scene/verite" brut
