#!/usr/bin/env bash
# Script a executer UNE SEULE FOIS sur le noeud de connexion Vulcan (acces Internet) avant `sbatch`.
# Pre-telecharge les poids `dinov2_vitb14_reg` (Apache 2.0) dans `$SCRATCH/hf_cache` afin que les
# noeuds de calcul s'executent strictement avec `HF_HUB_OFFLINE=1`.
set -euo pipefail

if command -v module >/dev/null 2>&1; then
    module purge || true
    module load python/3.13 || true
fi

export PYTHONNOUSERSITE=1
export HF_HOME="${HF_HOME:-${SCRATCH:-$HOME}/hf_cache}"
export TORCH_HOME="${TORCH_HOME:-${SCRATCH:-$HOME}/torch_cache}"
mkdir -p "${HF_HOME}" "${TORCH_HOME}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -f "${SCRIPT_DIR}/.venv/bin/activate" ]; then
    # shellcheck disable=SC1091
    source "${SCRIPT_DIR}/.venv/bin/activate"
fi

python -u - <<'PY'
import os
import timm

model_name = "vit_base_patch14_reg4_dinov2.lvd142m"
print(f"Pre-telechargement de {model_name} dans HF_HOME={os.environ['HF_HOME']}...")
m = timm.create_model(model_name, pretrained=True, dynamic_img_size=True)
print(f"OK : {sum(p.numel() for p in m.parameters())/1e6:.2f} M params en cache local.")
PY
