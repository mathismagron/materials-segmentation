#!/bin/bash
# E101, la porte : le relief lu dans la photo la plus de face vaut-il un entraînement ? Depuis methode-affinite-contexte :
#   RASTERS=<dossier> POIDS=<dossier> SORTIE=<dossier> bash labo/e101_porte.sh
# Deux réponses, sur les scènes tracées de contrôle (`9*_*.pt`) :
#   PORTE DES CANAUX : sans réseau. `face` sépare-t-il mieux deux tissus que `texture()`, et bouge-t-il moins quand l'inclinaison change ?
#   PORTE DES CARTES : avec N et N2 (`POIDS` non vide, carte graphique). Leurs cartes se contredisent-elles là où l'inclinaison change le plus ?
# Aucune photo réelle n'est lue. Chaque étape faite n'est pas refaite (changer `SORTIE` avec d'autres rasters ou d'autres poids).
#
# Si la porte est ouverte, les deux bras, mêmes graines et même lot (`LOT` : rasters d'entraînement, `DEPART` : poids de t13), recette de N (graine 41)
# et de N2 (graine 42, sur le lot corrigé). Le témoin est à réentraîner avec le code d'aujourd'hui :
#   python -m labo.face $LOT $FACES --fils 12
#   for g in 41 42; do                                  # LOT et FACES de la graine
#     R="--depart $DEPART --globales 8 --pas_total 18500 --graine $g --lot 12 --lr 3e-4 --chauffe 500 --p_recolore 0.25 --p_aveugle 0.12 --teinte --blanc 0.12 --sobre"
#     R="$R --plan 0.2,0.45,0.2,0.15 --photo 0.7 --traces $LOT --part_trace 1.0"
#     python -m labo.apprendre runs/E101/temoin_$g $R
#     python -m labo.apprendre runs/E101/face_$g $R --faces $FACES
#   done
# Puis, pour chaque réseau : bash labo/reel/evaluer_ici.sh <nom> <poids> <contrôle>
set -euo pipefail
RASTERS=${RASTERS:?dossier des rasters tracés de contrôle, recettes.jsonl dedans ou au-dessus}
SORTIE=${SORTIE:-runs/E101/porte}
POIDS=${POIDS:-}                      # dossier avec N.pt et N2.pt. Vide : la porte des canaux seule

cd "$(dirname "$0")/.."
P=${PYTHON:-$PWD/.venv/bin/python}
export PYTHONPATH=.${PYTHONPATH:+:$PYTHONPATH} W=${W:-$SORTIE} M=${M:-$SORTIE}  # `labo.commun` exige W et M à l'import, rien n'y est lu ici
mkdir -p "$SORTIE"

$P -m labo.face "$RASTERS" "$SORTIE/faces" --fils ${FILS:-12}
$P -m labo.inclinaison --tissus "$RASTERS" "$SORTIE/faces" | tee "$SORTIE/porte_canaux.txt"
if [ -n "$POIDS" ]; then
  $P -m labo.gpu "$SORTIE/lecture" --traces "$RASTERS" --lecture cadres --poids "$POIDS/N.pt,$POIDS/N2.pt"
  $P -m labo.inclinaison "$SORTIE/lecture" "$RASTERS" | tee "$SORTIE/porte_cartes.txt"
fi
