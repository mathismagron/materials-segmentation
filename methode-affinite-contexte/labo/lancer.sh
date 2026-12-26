#!/bin/bash
# Lance labo.version par paquets de huit cas, un verrou par paquet, pour laisser passer les autres calculs.
# Usage : bash labo/lancer.sh <qui> <dossier> <jeu> <version> <décalage> [cas...]
cd "$(dirname "$0")/.." || exit 1
qui=$1; dossier=$2; jeu=$3; mel=$4; dec=$5; shift 5
cas=("$@")
if [ ${#cas[@]} = 0 ]; then
  export W=${W:-C:/Users/xelem/.t3/worktrees/materials-segmentation/t3-f45ab8f5-408b23ae7353c30a/methode-affinite-contexte/runs}
  export M=${M:-C:/Cours/ENSEEIHT/3SN_M/S9/PBI_3D/BE/materials-segmentation/methode-affinite-contexte/runs}
  mapfile -t cas < <(PYTHONUTF8=1 .venv/Scripts/python -c "from labo.commun import *; print('\n'.join(TOUS + [c for c in CALAGE if c not in TOUS] + ['paire']))" | tr -d '\r')
fi
for ((i = 0; i < ${#cas[@]}; i += 8)); do
  bash runs/verrou.sh "$qui" -t 1700 .venv/Scripts/python -m labo.version "$dossier" "$jeu" "$mel" "$dec" "${cas[@]:i:8}"
done
