#!/bin/bash
# Refait lecture, partition de surface, rapatriement et note pour un réseau, depuis le PC et depuis methode-affinite-contexte :
#   bash labo/reel/tout.sh <nom> <poids,séparés> <décalage> [cadres|e045]
# Un poids : un fichier du PC (copié sur la machine), ou le nom d'un fichier de ~/s/poids/ sur la machine (N pour N.pt).
# `$MATERIALS_SEG_DATA/e085/reel/config.sh` donne PY (Python du PC), SOCLE (dossier `donnees` à jour), SSH et SYNC (scripts de la machine).
set -e
nom=${1:?nom}; poids=${2:?poids}; decalage=${3:?décalage}; lecture=${4:-cadres}
: "${MATERIALS_SEG_DATA:?}"
E="$MATERIALS_SEG_DATA/e085/reel"
. "$E/config.sh"
export PYTHONPATH=".:$SOCLE" PYTHONUTF8=1

"$SYNC" reel > /dev/null
ici=a_reel/methode-affinite-contexte
"$SSH" "mkdir -p ~/s/poids ~/donnees/bonn2011 ~/s/reel/journaux"

# Objets de Bonn : images copiées du PC, jamais la vérité, et jamais ailleurs
for o in minotaur buddha; do
  "$SSH" "test -f ~/donnees/bonn2011/$o/.ok" || {
    tar cf - -C "$MATERIALS_SEG_DATA/bonn2011" "$o/objet.json" "$o/maillage.ply" "$o/images" "$o/masques" | "$SSH" "tar xf - -C ~/donnees/bonn2011"
    "$SSH" "touch ~/donnees/bonn2011/$o/.ok"
  }
done

distants=""
i=0
for w in ${poids//,/ }; do
  i=$((i + 1))
  if [ -f "$w" ]; then
    "$SSH" "cat > ~/s/poids/${nom}_$i.pt" < "$w"
    distants="$distants,\$HOME/s/poids/${nom}_$i.pt"
  else
    distants="$distants,\$HOME/s/poids/$w.pt"
  fi
done
distants=${distants#,}

"$SSH" "set -e; cd ~/$ici; bash labo/reel/preparer.sh > ~/s/reel/journaux/preparer.log 2>&1 || { tail -5 ~/s/reel/journaux/preparer.log; exit 1; }
  export PYTHONPATH=. MATERIALS_SEG_DATA=\$HOME/donnees OMP_NUM_THREADS=1
  P=\$HOME/depot/methode-affinite-contexte/.venv/bin/python; L=\$HOME/s/reel/lus/$nom
  rm -rf \$L
  \$P -m labo.gpu \$L/vue --vues_de \$HOME/s/reel/refs --lot tout --poids $distants --lecture $lecture --garder --fils ${FILS:-6} \
    --decalages \$(\$P -c \"print(','.join(str(x) for x in sorted({0.0,0.5,1.0,1.5,float('$decalage')})))\") > ~/s/reel/journaux/gpu_$nom.log 2>&1 || { tail -15 ~/s/reel/journaux/gpu_$nom.log; exit 1; }
  \$P -m labo.surface \$L/vue \$HOME/s/reel/refs \$L/3d --decalage $decalage > ~/s/reel/journaux/surface_$nom.log 2>&1 || { tail -15 ~/s/reel/journaux/surface_$nom.log; exit 1; }
  tail -1 ~/s/reel/journaux/gpu_$nom.log; cat ~/s/reel/journaux/surface_$nom.log"

rm -rf "$E/lus/$nom"; mkdir -p "$E/lus/$nom" "$E/points"
"$SSH" "cd ~/s/reel/lus/$nom && tar cf - vue/*.npz 3d/*.npz" | tar xf - -C "$E/lus/$nom"
[ -n "$(ls "$E/points")" ] || "$SSH" "cd ~/s/reel/points && tar cf - ." | tar xf - -C "$E/points"
"$PY" -m labo.reel.noter noter "$nom" "$E/lus/$nom" --decalage "$decalage"
