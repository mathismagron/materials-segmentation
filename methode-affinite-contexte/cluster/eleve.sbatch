#!/bin/bash
#SBATCH --job-name=eleve
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=60G
#SBATCH --time=02:55:00
#SBATCH --output=%x-%j.out
# Une tête de 4 000 pas (E254). Variables : voir eleve_vulcan.sh. ETAPE=lire ou etiqueter pour les deux premières étapes
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"; module purge; module load python/3.13; source "${VENV_DIR:-$PWD/.venv}/bin/activate"
export S="${S:-$SCRATCH/affinite-contexte/s}" HF_HUB_OFFLINE=1
bash cluster/eleve_vulcan.sh "${ETAPE:-apprendre}"
