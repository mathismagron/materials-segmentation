#!/bin/bash
#SBATCH --job-name=d1
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=60G
#SBATCH --time=02:55:00
#SBATCH --array=1-6%1
#SBATCH --output=%x-%A_%a.out
# Une graine de D1, en tâches qui se suivent (`--array=1-6%1`) : chacune reprend l'état de la précédente. NOM, GRAINE, PAS et LOTS se donnent à la soumission.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"; module purge; module load python/3.13; source "${VENV_DIR:-$PWD/.venv}/bin/activate"
export S="${S:-$SCRATCH/affinite-contexte/s}" HF_HUB_OFFLINE=1
timeout --signal=TERM 172m bash cluster/v8_vulcan.sh d1 "${NOM:?}" "${GRAINE:-1}" "${PAS:-30000}" "${LOTS:?}" || [ $? = 124 ]   # coupée à temps : la suivante reprend au dernier état, gardé toutes les cinq minutes
