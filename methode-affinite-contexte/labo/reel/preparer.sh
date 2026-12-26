#!/bin/bash
# Sur la machine, une fois pour tous les réseaux : bash labo/reel/preparer.sh
# Télécharge MARTINE (dépôt Hugging Face public) et fait les rasters des photos, la référence couleur et les points de l'accord.
# Les objets de Bonn se copient depuis le PC (`tout.sh`). Chaque étape faite n'est pas refaite.
set -e
cd "$(dirname "$0")/../.."
export PYTHONPATH=. MATERIALS_SEG_DATA=${MATERIALS_SEG_DATA:-$HOME/donnees}
P=${PYTHON:-$HOME/depot/methode-affinite-contexte/.venv/bin/python}
R=$HOME/s/reel
mkdir -p "$R/journaux" "$MATERIALS_SEG_DATA/martine"
exec 9>"$R/preparer.lock"; flock 9

for x in docs calibration/lights moka_pot/gt moka_pot/mvps/d8 sneakers/gt sneakers/mvps/d4; do
  ok="$R/journaux/$(echo "$x" | tr / _).ok"
  [ -f "$ok" ] && continue
  curl -sfL --retry 5 "https://huggingface.co/datasets/Xelema/materials-segmentation/resolve/main/martine/$x.tar" | tar xf - -C "$MATERIALS_SEG_DATA/martine"
  touch "$ok"
done

lot() { $P -c "import json,sys;d=json.load(open('labo/reel/poses.json'))['objets'][sys.argv[1]];print(':'.join([d['jeu'],d['tier'],','.join(map(str,d['poses'])),sys.argv[1]]))" "$1"; }
refs() { OMP_NUM_THREADS=4 $P -m labo.refs "$R/refs" --lot "$(lot "$1")" --rangs 0 --dev cuda > "$R/journaux/refs_$1.log" 2>&1 || { tail -5 "$R/journaux/refs_$1.log"; return 1; }; }
if [ ! -f "$R/journaux/refs.ok" ]; then
  refs moka_pot & a=$!; refs minotaur & b=$!; refs buddha & c=$!
  wait $a; wait $b; wait $c
  refs sneakers
  OMP_NUM_THREADS=1 $P -m labo.accord preparer "$R/points" "$R/refs"
  touch "$R/journaux/refs.ok"
fi
if [ ! -f "$R/journaux/couleur.ok" ]; then
  pids=()
  for o in moka_pot minotaur buddha sneakers; do
    OMP_NUM_THREADS=1 $P -m labo.reel.couleur "$R/lus/couleur" --objets "$o" > "$R/journaux/couleur_$o.log" 2>&1 & pids+=($!)
  done
  for i in "${pids[@]}"; do wait "$i"; done
  touch "$R/journaux/couleur.ok"
fi
echo PREPARE
