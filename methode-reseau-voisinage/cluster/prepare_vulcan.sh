#!/usr/bin/env bash
# Preparation sur le noeud de connexion Vulcan (Internet disponible ici uniquement,
# jamais sur les noeuds de calcul : voir docs/cluster.md).
#
# Usage depuis la racine du depot sur Vulcan :
#   bash methode-reseau-voisinage/cluster/prepare_vulcan.sh

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
METHOD_DIR="${REPO_ROOT}/methode-reseau-voisinage"

export MATERIALS_SEG_DATA="${MATERIALS_SEG_DATA:-${SCRATCH}/materials-seg-data}"
export VENV_DIR="${VENV_DIR:-${SCRATCH}/venvs/reseau-voisinage}"
mkdir -p "${MATERIALS_SEG_DATA}" "$(dirname "${VENV_DIR}")" "${SCRATCH}/reseau-voisinage-runs"

echo "[1/3] Chargement de Python 3.13 et creation du virtualenv dans ${VENV_DIR}"
module purge
module load python/3.13

if [[ ! -d "${VENV_DIR}" ]]; then
    virtualenv --no-download "${VENV_DIR}"
fi
source "${VENV_DIR}/bin/activate"

echo "[2/3] Installation des dependances (roues Alliance prioritaire, --no-index si dispo)"
pip install --no-index --upgrade pip || pip install --upgrade pip
pip install --no-index torch numpy scipy pillow matplotlib pytest || \
    pip install torch numpy scipy pillow matplotlib pytest
pip install openexr trimesh huggingface-hub
pip install --no-deps -e "${REPO_ROOT}/donnees"
pip install --no-deps -e "${METHOD_DIR}"

echo "[3/3] Telechargement a la demande des donnees utiles pour T6 et evaluation dans ${MATERIALS_SEG_DATA}"
# Objets reels MARTINE de controle pour T6 (rock d8, plate d8, spheres, sneakers d4)
python -m donnees assurer martine rock plate --tiers d8
python -m donnees assurer martine sneakers --tiers d4
python -m donnees spheres

# Optionnel : scenes du banc de synthese pour evaluation finale gelee uniquement
# (jamais ouvertes pendant l'entrainement ni la calibration !)
# python -m donnees assurer synthetic s00_sphere_mate s01_sphere_coupee s02c_bande s03_croisement s06a_reflets s06b_rugosite_variable s07_bol --tiers d8

echo "Preparation terminee."
echo "  MATERIALS_SEG_DATA=${MATERIALS_SEG_DATA}"
echo "  VENV_DIR=${VENV_DIR}"
echo "Prochaine etape :"
echo "  sbatch methode-reseau-voisinage/cluster/smoke_t0_t6.sbatch"
