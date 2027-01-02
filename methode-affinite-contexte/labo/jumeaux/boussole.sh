#!/bin/bash
# La difficulté de nos scènes pour P9, loi par loi, aux mêmes graines.   bash labo/jumeaux/boussole.sh <sortie> <loi> <famille ou -> <graines> nom=options...
#   ex. bash labo/jumeaux/boussole.sh $S/bous v4+vrais chaussure_vraie 63000-63039 v8= v9=--mesuree v10="--mesuree --voisine"
set -u; D=$1 loi=$2 fam=$3 g=$4; shift 4; L=(); [ "$fam" = - ] && f= || f="--famille $fam"
for x in "$@"; do n=${x%%=*}; o=${x#*=}; l=$D/${n}_${fam}; mkdir -p $l
  [ -f $l/ok ] || { OMP_NUM_THREADS=1 $P -m labo.sim2.produire $l --loi $loi --graines $g --refs 1 --lampes 4 --coeurs ${COEURS:-5} --spp 64,16 $f $o > $l/journal.txt 2>&1 || { echo "ECHEC $n"; tail -n 4 $l/journal.txt; continue; }; tail -n 1 $l/journal.txt
    $P -W ignore -m labo.yeux decrire $l $l/yeux --tete $W/fines/P9.pt --images 5 --cote_fine 768-1280 --decalages 1 > $l/yeux.txt 2>&1 && touch $l/ok || tail -3 $l/yeux.txt; }
  L+=("$n=$l:$l/yeux"); done
$P -m labo.jumeaux.difficulte --lots "${L[@]}" --sortie $D/difficulte_$fam.json
