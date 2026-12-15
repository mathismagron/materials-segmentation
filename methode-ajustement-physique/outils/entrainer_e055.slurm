#!/bin/bash
#SBATCH --job-name=matseg-e055
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=6
#SBATCH --mem=48G
#SBATCH --time=2-00:00:00
#SBATCH --signal=B:USR1@300
#SBATCH --requeue
#SBATCH --output=e055-%j.log
#SBATCH --open-mode=append
set -euo pipefail

cd "${SLURM_SUBMIT_DIR:?}"
test -f matseg/apprendre.py
taille=${1:-moyen}
case "$taille" in
    moyen) lot=256; lr=0.00015 ;;
    grand) lot=128; lr=0.00008 ;;
    *) echo "Taille attendue, moyen ou grand" >&2; exit 2 ;;
esac
sortie="${SCRATCH:?}/matseg/E055/$taille-g55"
mkdir -p "$sortie"
exec 9>"$sortie/ecriture.lock"
flock -n 9 || { echo "Un entraînement utilise déjà $sortie" >&2; exit 1; }

module load python/3.13
export PYTHONNOUSERSITE=1 OMP_NUM_THREADS=2
virtualenv --no-download "${SLURM_TMPDIR:?}/matseg"
py="$SLURM_TMPDIR/matseg/bin/python"
"$py" -m pip install --no-index 'torch>=2.14.1,<2.16'
nvidia-smi
"$py" -c 'import torch; print(torch.__version__, torch.version.cuda, torch.cuda.get_device_name(0))'
sha256sum matseg/{apprendre,metrique,materiaux_continus}.py > "$sortie/sources-$SLURM_JOB_ID.sha256"
options=()
if [[ -f "$sortie/dernier.pt" ]]; then
    options+=(--reprise)
fi
echo "Sortie $sortie"
# exec transmet directement le signal de fin de réservation au processus Python.
exec "$py" -u -m matseg.apprendre --device cuda --bf16 --taille "$taille" \
    --lot "$lot" --lr "$lr" --graine 55 --pas 100000 --intervalle 500 \
    --sortie "$sortie" "${options[@]}"
