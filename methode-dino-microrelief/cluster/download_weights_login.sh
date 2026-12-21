#!/usr/bin/env bash
# Script a lancer sur le noeud de connexion Vulcan (Internet disponible) avant sbatch.
# Pre-telecharge les poids `dinov2_vitb14_reg` (Apache 2.0) dans $SCRATCH/hf_cache
# afin que les noeuds de calcul puissent tourner avec HF_HUB_OFFLINE=1.
set -euo pipefail

module purge
module load python/3.13

export PYTHONNOUSERSITE=1
export HF_HOME="${SCRATCH}/hf_cache"
export TORCH_HOME="${SCRATCH}/torch_cache"
mkdir -p "${HF_HOME}" "${TORCH_HOME}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${SCRIPT_DIR}/.venv/bin/activate"

python -u - <<'PY'
import os
import timm

model_name = "vit_base_patch14_reg4_dinov2.lvd142m"
print(f"Pre-telechargement de {model_name} dans HF_HOME={os.environ['HF_HOME']}...")
m = timm.create_model(model_name, pretrained=True, dynamic_img_size=True)
print(f"OK : {sum(p.numel() for p in m.parameters())/1e6:.2f} M params en cache.")
PY
