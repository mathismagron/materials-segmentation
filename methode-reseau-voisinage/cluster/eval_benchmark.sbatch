#!/bin/bash
#SBATCH --job-name=rv-eval-bench
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=02:00:00
#SBATCH --output=%x-%j.out
#SBATCH --error=%x-%j.err

# Evaluation gelee d'un checkpoint entraine sur les scenes du banc et MARTINE presentes dans MATERIALS_SEG_DATA.
# Aucune donnee du banc n'est jamais lue pendant l'entrainement : ce script sert uniquement a l'evaluation finale.
#
# Usage :
#   CHECKPOINT=$SCRATCH/reseau-voisinage-runs/v1-seed42-60k/checkpoint_best.pt \
#     sbatch methode-reseau-voisinage/cluster/eval_benchmark.sbatch

set -euo pipefail

REPO_ROOT="${SLURM_SUBMIT_DIR}"
if [[ -d "${REPO_ROOT}/methode-reseau-voisinage" ]]; then
    METHOD_DIR="${REPO_ROOT}/methode-reseau-voisinage"
else
    METHOD_DIR="${REPO_ROOT}"
fi

export MATERIALS_SEG_DATA="${MATERIALS_SEG_DATA:-${SCRATCH}/materials-seg-data}"
export VENV_DIR="${VENV_DIR:-${HOME}/venvs/reseau-voisinage}"
export CHECKPOINT="${CHECKPOINT:-${SCRATCH}/reseau-voisinage-runs/v1-seed42-60k/checkpoint_best.pt}"
export N_VIEWS="${N_VIEWS:-8}"
export MAX_LEDS="${MAX_LEDS:-16}"
export OUT_DIR="${OUT_DIR:-${SCRATCH}/reseau-voisinage-runs/eval-${SLURM_JOB_ID}}"
export HF_HUB_OFFLINE=1
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

mkdir -p "${OUT_DIR}"

module purge
module load python/3.13 libspatialindex
source "${VENV_DIR}/bin/activate"

echo "Noeud : $(hostname) | Checkpoint : ${CHECKPOINT} | Vues : ${N_VIEWS} | LED/vue : ${MAX_LEDS}"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader

if [[ ! -f "${CHECKPOINT}" ]]; then
    echo "ERREUR : checkpoint introuvable : ${CHECKPOINT}" >&2
    exit 1
fi

cd "${METHOD_DIR}"

# 1. Scenes classiques du banc de synthese (d8, maillages legers -> resultats rapides)
for OBJ in s00_sphere_mate s00_sphere_brillante s01_sphere_coupee s02c_bande s03_croisement s06a_reflets s06b_rugosite_variable s07_bol; do
    if [[ -f "${MATERIALS_SEG_DATA}/synthetic/${OBJ}/mvps/d8/sfm.json" ]] || \
       [[ -f "${MATERIALS_SEG_DATA}/synthetic-cluster/${OBJ}/mvps/d8/sfm.json" ]]; then
        echo "=== BANC d8 ${OBJ} (n_views=${N_VIEWS}) ==="
        python -m reseau_voisinage eval-scene \
            --jeu synthetic --objet "${OBJ}" --tier d8 --pose 0 \
            --n-views "${N_VIEWS}" --max-leds-per-view "${MAX_LEDS}" --device cuda --amp \
            --checkpoint "${CHECKPOINT}" --out-dir "${OUT_DIR}" || echo "ECHEC ${OBJ} (d8)" >&2
    fi
done

# 2. Nouvelles scenes realistes du banc de synthese (d4 sur Hugging Face)
for OBJ in s09_relief s10_sneaker s11_camera_cinema s12_montre s13_moulin_cafe s14_polaroid s15_tore_croisement; do
    if [[ -f "${MATERIALS_SEG_DATA}/synthetic/${OBJ}/mvps/d4/sfm.json" ]] || \
       [[ -f "${MATERIALS_SEG_DATA}/synthetic-cluster/${OBJ}/mvps/d4/sfm.json" ]]; then
        echo "=== BANC d4 ${OBJ} (n_views=${N_VIEWS}) ==="
        python -m reseau_voisinage eval-scene \
            --jeu synthetic --objet "${OBJ}" --tier d4 --pose 0 \
            --n-views "${N_VIEWS}" --max-leds-per-view "${MAX_LEDS}" --device cuda --amp \
            --checkpoint "${CHECKPOINT}" --out-dir "${OUT_DIR}" || echo "ECHEC ${OBJ} (d4)" >&2
    fi
done

# 3. Objets reels MARTINE d8 (avec evaluation verite/ post-inference si disponible)
for OBJ in rock plate lego moka_pot straw_hat; do
    if [[ -f "${MATERIALS_SEG_DATA}/martine/${OBJ}/mvps/d8/sfm.json" ]]; then
        echo "=== MARTINE d8 ${OBJ} (n_views=${N_VIEWS}) ==="
        python -m reseau_voisinage eval-scene \
            --jeu martine --objet "${OBJ}" --tier d8 --pose 0 \
            --n-views "${N_VIEWS}" --max-leds-per-view "${MAX_LEDS}" --device cuda --amp \
            --checkpoint "${CHECKPOINT}" --out-dir "${OUT_DIR}" || echo "ECHEC MARTINE d8 ${OBJ}" >&2
    fi
done

# 4. Objets reels MARTINE d4 (sneakers, lego d4 : maillages et images haute resolution)
for OBJ in sneakers lego; do
    if [[ -f "${MATERIALS_SEG_DATA}/martine/${OBJ}/mvps/d4/sfm.json" ]]; then
        echo "=== MARTINE d4 ${OBJ} (n_views=${N_VIEWS}) ==="
        python -m reseau_voisinage eval-scene \
            --jeu martine --objet "${OBJ}" --tier d4 --pose 0 \
            --n-views "${N_VIEWS}" --max-leds-per-view "${MAX_LEDS}" --device cuda --amp \
            --checkpoint "${CHECKPOINT}" --out-dir "${OUT_DIR}" || echo "ECHEC MARTINE d4 ${OBJ}" >&2
    fi
done

# 5. Tableau recapitulatif consolide
python - "${OUT_DIR}" <<'PY'
import json, pathlib, sys
out_dir = pathlib.Path(sys.argv[1])
rows = []
for p in sorted(out_dir.glob("*.json")):
    if p.name == "summary_table.json":
        continue
    d = json.loads(p.read_text())
    gm = d.get("gt_metrics", {})
    rows.append({
        "objet": d["objet"],
        "tier": d["tier"],
        "V": d["n_views_used"],
        "K_pred": d["k_final"],
        "K_gt": gm.get("k_gt", "-"),
        "mIoU": gm.get("miou", float("nan")),
        "ARI": gm.get("ari", float("nan")),
        "edge_AUC": gm.get("real_edge_auc", float("nan")),
        "cert_rec": gm.get("real_cert_recall", float("nan")),
        "cert_fpr": gm.get("real_cert_fpr", float("nan")),
        "pj_ok": gm.get("real_frac_pj_ok_on_bnd", float("nan")),
        "pu_ok": gm.get("real_frac_pu_ok_on_bnd", float("nan")),
        "d_ok": gm.get("real_frac_delta_ok_on_bnd", float("nan")),
        "pU": d["mean_p_u"],
        "kappa": d["kappa_obj"],
        "t_s": d["elapsed_s"],
    })
print("\n=== TABLEAU RECAPITULATIF EVALUATION ===")
print(f"{'objet':24s} {'tier':4s} {'V':2s} {'Kp':3s} {'Kgt':3s} {'mIoU':6s} {'ARI':6s} {'eAUC':6s} {'cRec':6s} {'cFPR':6s} {'pjOK':5s} {'puOK':5s} {'dOK':5s} {'pU':5s} {'s':5s}")
for r in rows:
    def f(x, w=6):
        return f"{x:{w}.3f}" if isinstance(x, float) and x == x else f"{'-':>{w}s}"
    def f2(x, w=5):
        return f"{x:{w}.2f}" if isinstance(x, float) and x == x else f"{'-':>{w}s}"
    print(f"{r['objet']:24s} {r['tier']:4s} {r['V']:2d} {r['K_pred']:3d} {str(r['K_gt']):>3s} "
          f"{f(r['mIoU'])} {f(r['ARI'])} {f(r['edge_AUC'])} {f(r['cert_rec'])} {f(r['cert_fpr'])} "
          f"{f2(r['pj_ok'])} {f2(r['pu_ok'])} {f2(r['d_ok'])} {r['pU']:5.2f} {r['t_s']:5.1f}")
(out_dir / "summary_table.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
PY

echo "Evaluation terminee. Resultats et figures PNG dans : ${OUT_DIR}"
