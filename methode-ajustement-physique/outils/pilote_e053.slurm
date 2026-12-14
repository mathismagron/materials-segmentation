#!/bin/bash
#SBATCH --job-name=matseg-e053
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=00:30:00
#SBATCH --output=e053-%j.log
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?}"
test -f matseg/pilote_local.py
module load python/3.13
virtualenv --no-download "${SLURM_TMPDIR:?}/matseg"
python_env="$SLURM_TMPDIR/matseg/bin/python"
"$python_env" -m pip install --no-index 'torch>=2.14.1,<2.16'
export OMP_NUM_THREADS=2
export PYTHONNOUSERSITE=1
nvidia-smi
"$python_env" -u -m matseg.pilote_local --sortie "runs/E053/${SLURM_JOB_ID:?}"

