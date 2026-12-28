#!/bin/bash
# Preuve finale : lectures des réseaux, avis des cinq têtes, cartes 3D aux réglages déjà fixés, notes et variantes. Avec HF_TOKEN.
#   OBJET=moka_pot bash ~/s/final.sh <réglages.json> "<réseaux>" <essai> [<essai>...]      répétition générale
#   OBJET=sneakers bash ~/s/final.sh ...                                                  une seule fois
# Attend : têtes dans ~/s/e107/tete_{f1,f2,d1,g1,g2}.pt, réseaux dans ~/s/poids/, rasters de `labo.refs` dans ~/s/eval/reel_refs/ (`labo/reel/evaluer_ici.sh` les fait), DINOv3 L accessible.
set -e
S=$HOME/s; P=$HOME/depot/methode-affinite-contexte/.venv/bin/python; export PYTHONPATH=. MATERIALS_SEG_DATA=$HOME/donnees HF_HOME=$HOME/hf W=$S M=$S OMP_NUM_THREADS=2
o=${OBJET:?}; regl=$1; reseaux=$2; shift 2; J=$S/journaux; F=$S/final/$o; mkdir -p $F/refs $F/photos $F/lecture; X=; [ $o != sneakers ] || X=--preuve_finale
[ ! -f $F/lu ] || { echo "déjà lu : une seule note"; exit 1; }
ln -sf $S/eval/reel_refs/${o}_* $F/refs/
lot=$($P -c "import json,sys;d=json.load(open('labo/reel/poses.json'))['objets'][sys.argv[1]];print(':'.join([d['jeu'],d['tier'],','.join(map(str,d['poses'])),sys.argv[1]]))" $o)
[ -f $F/photos.ok ] || { $P -m labo.visuel photo $F/refs $F/photos --lot "$lot" $X > $J/final_photo.log 2>&1; touch $F/photos.ok; }
T=
for n in f1 f2 d1 g1 g2; do
  [ -f $F/avis_$n.ok ] || { $P -m labo.tete_visuelle decrire $F/photos $F/avis_$n --tete $S/e107/tete_$n.pt --image base --cote 1024 $X > $J/final_$n.log 2>&1; touch $F/avis_$n.ok; }
  T=$T${T:++}$F/avis_$n; done
for r in $reseaux t13; do l=cadres; [ $r != t13 ] || l=e045
  [ -f $F/lu_$r.ok ] || { $P -m labo.gpu $F/lecture/$r --vues_de $F/refs --lot tout --garder --poids $S/poids/$r.pt --lecture $l --fils 5 --decalages 0.0,0.5,1.0,1.5 > $J/final_lu_$r.log 2>&1; touch $F/lu_$r.ok; }; done
$P -W ignore -m labo.reel.pile $regl $F/cartes --essais "$@" --tetes "toutes=$T" --objets $o --lectures $F/lecture --refs $F/refs --sans_note --decalages 0.25 $X
$P -m labo.surface $F/lecture/t13 $F/refs $F/cartes/t13_seul/$o/3d --decalage 0.5
echo CARTES; date +%T
touch $F/lu
for e in $(printf "%s@0.25 " "$@") t13_seul; do echo "== $e"; $P -m labo.reel.noter noter final_$e $F/cartes/$e/$o --objets $o; done
echo FINAL; date +%T
