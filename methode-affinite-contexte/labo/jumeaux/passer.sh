#!/bin/bash
# La photo et ses copies, de bout en bout.   bash labo/jumeaux/passer.sh <jeu> <objet> <tier> <refs> <versions,separées> [options de relever]
# Variables de labo/reel/chaine.sh (S, P, W), et COPIES, la racine des copies. CHAINE : version lue (G). SANS_PHOTO=1 : les copies seulement
set -u; j=$1 o=$2 t=$3 r=$4 v=$5; shift 5; COPIES=${COPIES:-$S/jumeaux}; export RAYONS=carte CACHE_PILES=${CACHE_PILES:-8}
mkdir -p $COPIES $S/journaux
$P -W ignore -m labo.jumeaux.relever $j $o $t $COPIES --refs $r --versions $v "$@" > $S/journaux/relever_$o.log 2>&1 || { echo "ECHEC relever $o"; grep -n "Error" -B3 $S/journaux/relever_$o.log | head -40; exit 1; }
grep -v "^pose" $S/journaux/relever_$o.log
c=${CHAINE:-G}
[ -n "${SANS_PHOTO:-}" ] || GARDER=1 bash labo/reel/chaine.sh $o labo/reel/chaine_$c.env $j:$t:$r:$o
for x in ${v//,/ }; do JUMEAU=$COPIES/$x A_PART=$x GARDER=1 bash labo/reel/chaine.sh $o labo/reel/chaine_$c.env $j:$t:$r:$o; done
