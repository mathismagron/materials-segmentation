#!/bin/bash
# Rend le lot dev3 sur la carte, une scène après l'autre, puis met chaque scène au format du banc.
#     nohup bash ~/dev3/rendre_tout.sh > ~/dev3/rendu.log 2>&1 &        [scènes...] pour n'en faire que quelques-unes
# Reprend après un arrêt : une pose finie est sautée, une scène finalisée aussi. Avancement : ~/dev3/AVANCEMENT.
# Une seule scène est en mémoire de carte à la fois. Le rendu s'arrête si Blender dépasse MEMOIRE_MAX Mio de carte.
set -uo pipefail
. ~/dev3/env.sh
B=$MATERIALS_SEG_DATA/$MATSEG_BANC BLENDER=${BLENDER:-$HOME/blender/blender} MEMOIRE_MAX=${MEMOIRE_MAX:-10000}
POSES="0 8 10 13 24 73 77 83"
A=~/dev3/AVANCEMENT J=~/dev3/journaux
mkdir -p "$J"; cd "$C"
exec 9> ~/dev3/rendre_tout.verrou
flock -n 9 || { echo "déjà en cours"; exit 1; }
dire() { echo "$(date '+%F %T') $*" | tee -a "$A"; }
trap 'kill ${pid:-} 2>/dev/null; dire "arrêté"; exit 130' INT TERM
[ $# -gt 0 ] || set -- $(ls -d "$B"/e[01]*/ | xargs -n 1 basename)
$P dev3/exclusions.py --machine ~/s > "$J/exclusions.log" 2>&1 || { dire "un modèle est interdit, voir journaux/exclusions.log"; exit 1; }
echecs= n=0 total=$# debut_lot=$(date +%s)
for s in "$@"; do
    n=$((n + 1)); v=$B/$s/verite
    if [ -f "$B/$s/FINI" ]; then dire "$n/$total $s : déjà finie"; continue; fi
    [ -f "$v/scene.json" ] || { dire "$s : pas préparée"; echecs="$echecs $s"; continue; }
    [ "$(df --output=avail -BM ~ | tail -1 | tr -dc 0-9)" -gt 2500 ] || { dire "moins de 2,5 Go libres sur le disque, arrêt"; exit 1; }
    dire "$n/$total $s : rendu"; debut=$(date +%s) pic=0
    nice -n 5 "$BLENDER" -b --factory-startup --python-exit-code 1 -P dev2/rendre_dev2.py -- "$v" --gpu --poses $POSES > "$J/$s.log" 2>&1 &
    pid=$!
    while kill -0 $pid 2>/dev/null; do
        m=$(nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader,nounits | awk -F', *' -v p=$pid '$1 == p {print $2}')
        [ "${m:-0}" -gt $pic ] && pic=$m
        if [ $pic -gt "$MEMOIRE_MAX" ]; then dire "$s : $pic Mio de carte, plus que $MEMOIRE_MAX, rendu arrêté"; kill $pid; fi
        sleep 2
    done
    if ! wait $pid; then dire "$s : échec du rendu, voir journaux/$s.log"; tail -3 "$J/$s.log"; echecs="$echecs $s"; continue; fi
    grep -q '^GPU' "$J/$s.log" || { dire "$s : le rendu n'a pas pris la carte"; echecs="$echecs $s"; continue; }
    dire "$s : rendue en $(($(date +%s) - debut)) s, $pic Mio de carte au plus, mise au format"
    if $P dev3/fabriquer_dev3.py planche "$s" > "$J/fin_$s.log" 2>&1 && $P dev3/fabriquer_dev3.py finaliser "$s" >> "$J/fin_$s.log" 2>&1 \
        && $P dev3/fabriquer_dev3.py verifier "$s" >> "$J/fin_$s.log" 2>&1; then
        date '+%F %T' > "$B/$s/FINI"
        dire "$s : finie, $(du -sh "$B/$s" | cut -f1), $(grep -c '^pose' "$J/$s.log") poses rendues cette fois"
    else
        dire "$s : échec de la mise au format, voir journaux/fin_$s.log"; tail -3 "$J/fin_$s.log"; echecs="$echecs $s"
    fi
done
[ -z "$echecs" ] && dire "tout est fini en $(( ($(date +%s) - debut_lot) / 60 )) min" || { dire "à relancer :$echecs"; exit 1; }
