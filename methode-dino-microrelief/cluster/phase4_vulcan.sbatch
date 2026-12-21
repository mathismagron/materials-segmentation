#!/usr/bin/env bash
#SBATCH --job-name=dino-relief-phase4
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=03:00:00
#SBATCH --signal=B:USR1@120
#SBATCH --output=slurm-%x-%j.out

set -euo pipefail

# Chaine Phase 4 autonome et 100 % hors-ligne sur noeud de calcul Vulcan (docs/cluster.md)
# Prerequis sur noeud de connexion : bash cluster/download_weights_login.sh
module purge
module load python/3.13 cuda/12.6

export PYTHONNOUSERSITE=1
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export HF_HOME="${SCRATCH}/hf_cache"
export TORCH_HOME="${SCRATCH}/torch_cache"
export MATERIALS_SEG_DATA="${SCRATCH}/materials-seg-data"
export PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True"
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-8}"

cd "${SLURM_SUBMIT_DIR}"
mkdir -p runs/phase4
source "${SLURM_SUBMIT_DIR}/.venv/bin/activate"

PACKS_V16="rock_d8_v16,sneakers_d4_v16,null_flat_glossy_print,null_uniform_weave,null_bicolor_curved_weave"

# 1. Extraction streaming F1-4 V=16 + 3 temoins nuls externes (zero rtree, zero eigvalsh)
python -u -m dino_relief.cli extract-phase4 --out-dir runs/phase4/packs --n-views 16

# 2a. Entrainement duel_v4 sur GPU local (4000 pas, 280 px) + inference V=16
python -u -m dino_relief.train_duel \
  --packs-dir runs/phase4/packs \
  --out-dir runs/phase4/duel_v4 \
  --packs "${PACKS_V16}" \
  --steps 4000 --n-pairs 6 --img-size 280

# 2b. Extraction hors-ligne DINOv2 zero-shot (rot90 + 2 echelles) + WPHC GPU (sans Modal)
python -u -m dino_relief.zeroshot_local \
  --packs-dir runs/phase4/packs \
  --out-dir runs/phase4/zeroshot_v16 \
  --packs "${PACKS_V16}"

# 3. Evaluation complete Phase 4 (d8 V=8/V=1 + homogenes + s03 recolore + sneakers d4 V=16/V=1)
python -u -m dino_relief.cli eval-phase3 \
  --out-dir runs/phase4/eval_final \
  --packs-dir runs/phase4/packs \
  --dora-dir runs/phase4/duel_v4/feats \
  --wphc-dir runs/phase4/zeroshot_v16 \
  --zs-dir runs/phase4/zeroshot_v16 \
  --zs-weight 1.0 \
  --null-whiten-lam 0.01 \
  --micro-vtag v16 \
  --views 8,1 \
  --modes geo_albedo,geo "$@"

# 4. Verification coherence 3D multi-vues P7 sur 4 poses de sneakers d4
python -u -m dino_relief.cli eval-3d-consistency \
  --pred-pose0 runs/phase4/eval_final/pred_sneakers_d4_v8_geo_albedo.npz \
  --pack-v16 runs/phase4/packs/sneakers_d4_v16.npz \
  --pred-v1 runs/phase4/eval_final/pred_sneakers_d4_v1_geo.npz \
  --pred-v16-geo runs/phase4/eval_final/pred_sneakers_d4_v8_geo.npz \
  --out-json runs/phase4/eval_final/consistency_3d_sneakers.json \
  --poses "0,9,16,75"
