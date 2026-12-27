#!/bin/bash
# Évalue un réseau d'un bout à l'autre sur la machine, vérité comprise (depuis E095, le PC ne sert plus) :
#   bash labo/reel/evaluer_ici.sh <nom> <poids[,poids]> <dossier de contrôle|-> [dev|sneakers] [décalage|-] [cadres|e045]
# `sneakers` : la preuve finale, une seule fois, à la fin. Sans dossier de contrôle, le décalage 0,5 est imposé.
# Sorties : ~/s/eval/<nom>/resume.{json,txt}
set -e
cd "$(dirname "$0")/../.."
nom=${1:?nom}; poids=${2:?poids}; controle=${3:--}; objets=${4:-dev}; decalage=${5:--}; lecture=${6:-cadres}  # e045 : les réseaux à une seule vue, comme t13
export PYTHONPATH=. MATERIALS_SEG_DATA=${MATERIALS_SEG_DATA:-$HOME/donnees} OBJETS_REELS=$objets
[ "$controle" != - ] || [ "$decalage" != - ] || decalage=0.5
[ "$objets" != sneakers ] || nom=${nom}_sneakers
E=$HOME/s/eval; O=$E/$nom; mkdir -p "$O"
P=$HOME/depot/methode-affinite-contexte/.venv/bin/python
[ -f "$E/comparaison.txt" ] || echo "rasters refaits à la bonne échelle de Bonn (E095)" > "$E/comparaison.txt"
t0=$(date +%s)
SURF_DEC=0.5 bash labo/reel/evaluer_machine.sh "$nom" "$poids" $lecture "$controle" "$decalage" surface 0 > "$O/machine.log" 2>&1 || { tail -20 "$O/machine.log"; exit 1; }
$P -m labo.reel.evaluer resumer "$O" --poids "$poids" --secondes $(($(date +%s) - t0))
