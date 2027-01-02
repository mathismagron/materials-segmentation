#!/bin/bash
# Second tour du juge, sur MARTINE et Bonn seulement : copies refaites dans un autre dossier, mêmes photos.   bash labo/jumeaux/ressemblance2.sh <nom du tour> <copies> <sortie.json> [options de relever]
t=$1 c=$2 s=$3; shift 3; A=$S/sonde_lu; export COPIES=$S/sonde_$t; L=$S/sonde_lu_$t; mkdir -p $L; ln -sfn $A/finale_j60 $L/finale_j60
sed "s#sonde_lu#sonde_lu_$t#g" labo/jumeaux/sonder.sh > /tmp/sonder_$t.sh
un() { o=$2; bash /tmp/sonder_$t.sh "$@" --essais 300 $X > $S/journaux/ress_${t}_$o.txt 2>&1; grep "^ECHEC" $S/journaux/ress_${t}_$o.txt; }; X="$*"
un martine moka_pot d8 0,43,69,30,59,15,83,42 $c --pas 0.2
un martine rock d8 0,24,40,12,52,70 $c --pas 0.2
un martine plate d8 0,43,69,30,59,15 $c --pas 0.2
un bonn2012 Shoe d8 0,3,6,9,12,15,18,21 $c --pas 0.15
un bonn2011 minotaur d8 0,27,9,11,18,14,28,29 $c
grep -h "F0" $S/journaux/sonder_{moka_pot,rock,plate,Shoe,minotaur}.log | cut -c1-120
$P -W ignore -m labo.jumeaux.juger $s --objets moka_pot,rock,plate,Shoe,minotaur --copies $c --racine $L
