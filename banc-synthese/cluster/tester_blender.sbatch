#!/bin/bash
#SBATCH --job-name=banc-test
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=0:30:00
#SBATCH --output=journaux/%x_%j.out
# Une pose d'essai de la première tâche : Blender portable, GPU vu en OptiX, temps de rendu, mémoire.
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
BLENDER="${BLENDER52:-$HOME/blender-5.2.6-linux-x64/blender}"
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader
"$BLENDER" -b --factory-startup --version | head -1
read -r scene debut fin version < <(head -1 taches.txt)
t0=$(date +%s)
"$BLENDER" -b --factory-startup --python-exit-code 1 -P code/blender/rendre.py -- \
    "$PWD/synthetic/$scene/verite" --gpu --poses "$debut" --sortie "$PWD/essai_brut"
echo "essai $scene pose $debut terminé en $(( $(date +%s) - t0 )) s"
