#!/bin/bash
# Sur le nœud de connexion, depuis le dossier extrait de banc.tar, en arrière-plan :
#   nohup bash code/cluster/lancer.sh > lancer.log 2>&1 &
# Essai d'une pose, rendus GPU, finalisation et contrôles, puis publication sur Hugging Face (Internet ici seulement).
set -euo pipefail
cd "$(dirname "$0")/../.."
racine="$PWD"
mkdir -p journaux
echo "essai d'une pose, $(date -Is)"
sbatch --wait tester_blender.sbatch
grep -q "^pose" journaux/banc-test_*.out || { echo "essai raté : voir journaux/banc-test_*.out"; exit 1; }
rendu=$(sbatch --parsable rendre.sbatch)
fin=$(sbatch --parsable --dependency=afterok:"$rendu" finaliser.sbatch)
echo "rendus $rendu, finalisation $fin, $(date -Is)"
while squeue -h -j "$rendu,$fin" 2>/dev/null | grep -q .; do sleep 300; done
if sacct -j "$fin" -n -X -o State | grep -v COMPLETED | grep -q .; then
    echo "finalisation incomplète : voir journaux/banc-finaliser_*.out"
    exit 1
fi
cd donnees_code
module load python/3.13 2>/dev/null || true
MATERIALS_SEG_DATA="$racine" .venv/bin/python -m donnees publier synthetic $(tr '\n' ' ' < "$racine/scenes.txt") \
    --quoi commun d4 verite
echo "publié sur Hugging Face, $(date -Is)"
