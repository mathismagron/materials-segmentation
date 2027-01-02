#!/bin/bash
# Le corps commun des tâches de la loi v8 et de D1 (E231, E232). Tourne tel quel sous bash sur une machine à une L40S, ou sous Slurm par les trois `v8_*.sbatch`.
#   bash cluster/v8_vulcan.sh lot <nom> <loi> <première graine> <dernière>     des scènes sous deux appareils
#   bash cluster/v8_vulcan.sh avis <nom>                                       la description de P9 de chaque lecture du lot
#   bash cluster/v8_vulcan.sh d1 <nom> <graine> <pas> "<lots>"                  un réseau. Coupé, il reprend où il en était
# Variables : S (dossier de travail, scenes/ yeux/ bras/ W/ dedans), P (python). OPTIONS : options de plus pour `labo.apprendre`. LOI_OPTIONS : options de plus pour `labo.sim2.produire`, par exemple `--mesuree --voisine`
set -euo pipefail
S=${S:?dossier de travail}; P=${P:-python}; export SIM2=${SIM2:-$S} PYTHONPATH=.:../donnees PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
mkdir -p "$S/scenes" "$S/yeux" "$S/bras"
case $1 in
  lot) OMP_NUM_THREADS=1 $P -m labo.sim2.produire "$S/scenes/$2" --loi "$3" --graines "$4-$5" --refs 2 --tasser --brut 0 --lampes 4 --coeurs "${COEURS:-14}" --spp 64,48 --appareils 2 ${LOI_OPTIONS:-};;
  avis) $P -m labo.yeux decrire "$S/scenes/$2" "$S/yeux/$2" --tete "$S/W/fines/P9.pt" --images 5 --cote_fine 768-1280 --decalages 1;;
  d1) T=(); F=(); for l in $5; do T+=("$S/scenes/$l/rasters"); F+=("$S/yeux/$l"); done
    # Recette de D1c et D1d, les deux réseaux gardés. Pas de vraies photos d'une seule matière (E235 : le réseau réunit tout). `--rapprocher` : les avis de P9 rapprochés au hasard, comme sur de vraies photos (E237)
    $P -m labo.apprendre "$S/bras/$2" --depart "$S/W/reseaux/M1.pt" --globales 8 --pas_total "$4" --graine "$3" --lot 12 --lr 2e-4 --chauffe 500 --p_aveugle 0.12 --teinte --blanc 0.12 --sobre --plan 0.2,0.45,0.2,0.15 \
      --p_paire 0.3 --part_trace 1.0 --p_separe 0.5 --p_sans_plus 0.25 --plus --jetons 96 --eval_toutes 5 --rapprocher 0.5 --traces "${T[@]}" --faces "${F[@]}" ${OPTIONS:-};;
  *) echo "lot, avis ou d1"; exit 1;;
esac
