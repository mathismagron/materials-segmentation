#!/bin/bash
# Rend sur processeur les scènes préparées du second verdict, une pose par prise de verrou, pour laisser passer les
# autres calculs du PC. Se lance depuis n'importe où, en arrière-plan. Une pose finie (fichier `fait` dans ses deux
# moitiés) est sautée, donc la boucle se reprend après une coupure. Une scène finalisée est sautée aussi.
# Usage : bash verdict2/rendre_local.sh [scenes...]
# Le nombre d'échantillons et le mode de rendu sont dans scene.json.
# Variables : FILS (14 au plus), BANC (dossier sous la racine des données), POSES, TEMPS_MAX (secondes par pose).
cd "$(dirname "$0")/.." || exit 1
BLENDER=${BLENDER:-D:/blender-portable/blender-4.2.8-windows-x64/blender.exe}
DONNEES=${MATERIALS_SEG_DATA:-D:/materials-seg-data}/${BANC:-verdict2-affinite}
FILS=${FILS:-14}
[ "$FILS" -le 14 ] || FILS=14
export FILS
LIBRE_MIN_GO=10
scenes=("$@")
[ ${#scenes[@]} -gt 0 ] || scenes=(w01 w02 w03 w04 w05 w06 w07 w08)
rates=0
for k in ${POSES:-0 8 10 13 24 73 77 83}; do
  for s in "${scenes[@]}"; do
    verite=$DONNEES/$s/verite
    pose=$(printf 'pose_%02d' "$k")
    if [ -f "$verite/$pose/materiau.png" ] || [ -f "$verite/brut/$pose/b/fait" ]; then continue; fi
    for disque in "$DONNEES" .; do
      libre=$(df -BG --output=avail "$disque" | tail -1 | tr -dc 0-9)
      if [ "$libre" -lt "$LIBRE_MIN_GO" ]; then echo "moins de $LIBRE_MIN_GO Go libres, arrêt"; exit 2; fi
    done
    bash runs/verrou.sh verdict -b -t "${TEMPS_MAX:-1500}" "$BLENDER" -b --factory-startup --python-exit-code 1 \
      -P ../banc-synthese/blender/rendre.py -- "$verite" --poses "$k" --fils "$FILS" > "$verite/journal_rendu.txt" 2>&1
    code=$?
    if [ $code -ne 0 ]; then rates=$((rates + 1)); echo "$s $pose : échec, code $code"; else
      echo "$s $pose : $(grep -h -o '^pose.*' "$verite/journal_rendu.txt" | tr '\n' ' ')"; fi
  done
done
echo "fini, $rates échec(s)"
exit $((rates > 0))
