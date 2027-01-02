#!/bin/bash
# Sonde rapide : P9 seule, sur les vues de référence seules. Une à deux minutes par copie, sans apprentissage ni chaîne.
#   bash labo/jumeaux/sonder.sh <jeu> <objet> <tier> <refs> <versions> [options de relever]
set -u; j=$1 o=$2 t=$3 r=$4 v=$5; shift 5; export RAYONS=carte CACHE_PILES=8 JETONS=60 COPIES=${COPIES:-$S/sonde}
mkdir -p $COPIES $S/journaux; L=$S/journaux/sonder_$o.log
$P -W ignore -m labo.jumeaux.relever $j $o $t $COPIES --refs $r --vues 1 --versions $v "$@" > $L 2>&1 || { echo "ECHEC relever $o"; grep -n Error -B3 $L | tail -20; exit 1; }
n=$(echo $r | tr , '\n' | wc -l)
for x in photo ${v//,/ }; do
  T=$S/sonde_lu/finale_j60/$o; export JUMEAU=; [ $x = photo ] || { T=$S/sonde_lu/finale_${x}_j60/$o; export JUMEAU=$COPIES/$x; }; mkdir -p $T
  c() { [ $(ls $T/$1/${o}_*__0.$2 2>/dev/null | wc -l) -ge $n ]; }
  c refs pt || $P -m labo.refs $T/refs --vues 1 --rangs 0 --dev cuda --lot "$j:$t:$r:$o" >> $L 2>&1
  c photos npz || $P -m labo.lampes reel $T/refs $T/photos --lot "$j:$t:$r:$o" >> $L 2>&1
  c avis/P9v npz || $P -W ignore -m labo.tete_fine decrire $T/photos $T/avis/P9v --tete $W/fines/P9.pt --rasters $T/refs --cote 768-1280 --essais 1 >> $L 2>&1
  c avis/P9v npz || { echo "ECHEC $x"; tail -4 $L; }
done; unset JUMEAU
$P -W ignore -m labo.jumeaux.confronter $S/sonde_lu/conf_$o.json --objets $o --versions photo,$v --avis P9v=avis/P9v --racine $S/sonde_lu
