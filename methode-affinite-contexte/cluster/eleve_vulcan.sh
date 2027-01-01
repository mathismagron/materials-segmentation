#!/bin/bash
# La chaîne étiquette de vrais objets, la tête visuelle apprend dessus (E253, E254). Tourne sous bash sur une machine à une L40S, ou sous Slurm par `eleve.sbatch`.
#   OBJETS="a b" bash cluster/eleve_vulcan.sh lire          la chaîne G lit chaque objet, et garde ses pièces
#   OBJETS="a b" bash cluster/eleve_vulcan.sh etiqueter     les couples de pièces dont elle est sûre
#   NOM=P15 bash cluster/eleve_vulcan.sh apprendre          la tête. TEMOIN=1 : les mêmes pas sans vrais objets. Coupée, elle reprend à son dernier multiple de 500 pas
#   OBJETS=wood PAS=20 bash cluster/eleve_vulcan.sh tout essai   les trois, pour voir si tout tourne
# Variables : S (dossier de travail), P (python), JEU et POSES (martine et vingt-quatre poses par défaut), SIMULEES (lots de scènes simulées, l'ancre), GRAINE, PAS, PART (part des vrais objets, 40 sur 100)
set -euo pipefail
S=${S:?dossier de travail}; P=${P:-python}; W=${W:-$S/W}; export S P W M=${M:-$S} PYTHONPATH=.:../donnees RAYONS=carte CACHE_PILES=${CACHE_PILES:-8} PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
JEU=${JEU:-martine:d8}; POSES=${POSES:-0,43,69,30,59,15,83,42,35,17,72,52,9,77,7,48,61,25,67,38,74,28,22,29}; E=$S/scenes/eleve; mkdir -p "$S/scenes" "$S/fine" "$S/journaux"
lire() { for o in $OBJETS; do GARDER=pieces bash labo/reel/chaine.sh $o labo/reel/chaine_G.env "$JEU:$POSES:$o"; done; }
etiqueter() {
  for o in $OBJETS; do F=$S/finale_j60/$o; JETONS=60 $P -W ignore -m labo.reunir faire $F/G_j60 $F/G_j60/reglages.json $S/cartes/Gm_j60_$o --essai "D1c+q~" --decoupe $F/G_j60/sortie --rasters $F/refs --nappes $F/nappes --lectures $F/lectures \
    --niveaux=rel_0.35_10_0.25 --contact 0.25 --trame $F/G_j60/trame:1 --tetes q=$F/avis/P9v --sans_verite --objets $o --fils 1; done
  $P -m labo.eleve preparer $E --objets "$(echo $OBJETS | tr ' ' ,)" --travail $S/finale_j60 --mesures "$S/cartes/Gm_j60_{objet}/mesures/D1c+q~/{objet}.pt"; }
apprendre() {
  n=${NOM:?nom de la tête}; L=(); T=(); [ -n "${TEMOIN:-}" ] || { L+=($E/liste.json); T+=(eleve:${PART:-40}); }
  for l in ${SIMULEES:-}; do f=$S/fine/$l.liste.json; [ -f $f ] || $P -m labo.lampes lister $f $S/scenes/$l; L+=($f); T+=($l:$((60 / $(echo $SIMULEES | wc -w)))); done
  $P -m labo.tete_fine apprendre $S/fine/$n.pt --simulees "${L[@]}" --depart $W/fines/P9.pt --relief --greffe 12 --rang 16 --taux_corps 1e-4 --taux 2.5e-4 --taux_socle 0.1 --graine ${GRAINE:-41} --pas ${PAS:-4000} --lot 4 --images 5 --cote 768 \
    --part 1 --part_dumas 0 --couleur 0.15,0.5,0.5 --decor 0.1 --paires 0.5 --ouvriers ${OUVRIERS:-6} --parts "$(IFS=,; echo "${T[*]}")"; }
case ${1:-} in lire) lire;; etiqueter) etiqueter;; apprendre) apprendre;; tout) NOM=${2:?nom}; lire; etiqueter; apprendre;; *) echo "lire, etiqueter, apprendre ou tout"; exit 1;; esac
