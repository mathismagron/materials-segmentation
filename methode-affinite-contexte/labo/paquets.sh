#!/bin/bash
# Lance un module du labo par paquets de huit cas, un verrou par paquet. Usage : bash labo/paquets.sh <module> <args...> -- [cas...]
cd "$(dirname "$0")/.." || exit 1
export W=${W:-C:/Users/xelem/.t3/worktrees/materials-segmentation/t3-f45ab8f5-408b23ae7353c30a/methode-affinite-contexte/runs}
export M=${M:-C:/Cours/ENSEEIHT/3SN_M/S9/PBI_3D/BE/materials-segmentation/methode-affinite-contexte/runs}
module=$1; shift; args=()
while [ $# -gt 0 ] && [ "$1" != "--" ]; do args+=("$1"); shift; done; shift
cas=("$@")
[ ${#cas[@]} = 0 ] && mapfile -t cas < <(PYTHONUTF8=1 .venv/Scripts/python -c "from labo.commun import *; print('\n'.join(TOUS))" | tr -d '\r')
for ((i = 0; i < ${#cas[@]}; i += 8)); do bash runs/verrou.sh moi -t 1700 .venv/Scripts/python -m "labo.$module" "${args[@]}" "${cas[@]:i:8}"; done
