#!/bin/bash
#SBATCH --job-name=vlm
#SBATCH --account=aip-hervete
#SBATCH --gres=gpu:l40s:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=60G
#SBATCH --time=02:55:00
#SBATCH --output=%x-%j.out
# Apprendre à un modèle de vision et langage ouvert à regrouper des pièces par matière (E256). Variables :
#   DEPART : un adaptateur à prolonger, pour dépasser trois heures en plusieurs tâches
#   NOM, GRAINE (256), PAS (330 : 1 h 40 d'une L40S), MODELE (dossier, Qwen3-VL-8B-Instruct), LISTE (labo.lampes lister), VLM_ENV (environnement à part : torch, transformers, peft, accelerate, zstandard, scipy, embreex)
# L'adaptateur s'écrit tous les cent pas. Une tâche coupée repart de zéro : rester sous trois heures.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"; module purge; module load python/3.13; source "${VLM_ENV:?environnement du modèle}/bin/activate"
export S="${S:-$SCRATCH/affinite-contexte/s}" HF_HUB_OFFLINE=1 PYTHONPATH=.:../donnees
python -m labo.vlm_apprendre apprendre "${LISTE:?liste des scènes}" "$S/vlm_poids/${NOM:?nom}" --modele "${MODELE:?dossier du modèle}" --pas "${PAS:-330}" --graine "${GRAINE:-256}" --ouvriers 6 ${DEPART:+--depart "$DEPART"}
