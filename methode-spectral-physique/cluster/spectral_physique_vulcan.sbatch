#!/bin/bash
#SBATCH --account=aip-hervete
#SBATCH --job-name=spectral-physique-cpu
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=02:30:00
#SBATCH --output=%x-%A_%a.out
#SBATCH --error=%x-%A_%a.err

# Script SLURM CPU pour Vulcan (Alliance / PAICE, docs/cluster.md).
# - Zero GPU (partition CPU cpubase_bycore_b1 deduite de --time <= 3 h).
# - --mem explicite (DefMemPerNode=UNLIMITED sur Vulcan).
# - Internet disponible uniquement sur le noeud de connexion : preparer les donnees
#   et le virtualenv (roues Alliance, pip install --no-index) avant sbatch.

set -euo pipefail

export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
export OPENBLAS_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
export MKL_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
export NUMEXPR_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
export PYTHONNOUSERSITE=1

module purge
module load python/3.13

VENV_DIR="${VENV_DIR:-${HOME}/venvs/spectral-physique}"
if [[ ! -d "${VENV_DIR}" ]]; then
    echo "Virtualenv absent : ${VENV_DIR}" >&2
    echo "Creer sur le noeud de connexion avec : virtualenv --no-download ${VENV_DIR} && source ${VENV_DIR}/bin/activate && pip install --no-index numpy scipy scikit-learn scikit-image trimesh embreex openexr pillow matplotlib" >&2
    exit 1
fi
source "${VENV_DIR}/bin/activate"

export MATERIALS_SEG_DATA="${MATERIALS_SEG_DATA:-${SCRATCH}/materials-seg-data}"
METHODE_DIR="${METHODE_DIR:-${SLURM_SUBMIT_DIR}}"
OUT_DIR="${OUT_DIR:-${SCRATCH}/runs/spectral-physique/${SLURM_JOB_ID}}"
CAL_FILE="${CAL_FILE:-${OUT_DIR}/calibration.json}"
mkdir -p "${OUT_DIR}"

# Liste des scenes autorisees uniquement (hors objets fermes du socle).
SCENES=(
    "s04_facettes:synthetic:d8"
    "s06b_rugosite_variable:synthetic:d8"
    "s03_croisement:synthetic:d8"
    "moka_pot:martine:d8"
    "s09_relief:synthetic-cluster:d4"
    "s12_montre:synthetic-cluster:d4"
    "s15_tore_croisement:synthetic-cluster:d4"
)

if [[ ! -f "${CAL_FILE}" ]]; then
    python -m spectral_physique.cli calibrer \
        --sortie "${CAL_FILE}"
fi

IDX="${SLURM_ARRAY_TASK_ID:-0}"
if [[ "${IDX}" -lt 0 || "${IDX}" -ge "${#SCENES[@]}" ]]; then
    echo "Indice SLURM_ARRAY_TASK_ID hors plage : ${IDX}" >&2
    exit 1
fi

IFS=":" read -r OBJET JEU TIER <<< "${SCENES[$IDX]}"
echo "Execution ${OBJET} (${JEU}, ${TIER}) sur ${SLURM_CPUS_PER_TASK} coeurs CPU"

python -m spectral_physique.cli segmenter \
    --jeu "${JEU}" \
    --objet "${OBJET}" \
    --tier "${TIER}" \
    --pose 0 \
    --vues 8 \
    --calibration "${CAL_FILE}" \
    --sortie "${OUT_DIR}/${OBJET}_${TIER}_v8_p0.npz"
