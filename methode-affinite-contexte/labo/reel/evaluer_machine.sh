#!/bin/bash
# Partie machine de `evaluer.sh`, lancée détachée. Tout va dans ~/s/eval, et une étape finie (fichier .ok) ne se refait pas.
# evaluer_machine.sh <nom> <poids> <lecture> <controle|-> <décalage|-> <surface> <sans_plus 0|1> [arguments de surface2]
set -e
cd "$(dirname "$0")/../.."
nom=$1; poids=$2; lecture=$3; controle=$4; decalage=$5; surface=$6; sans=$7; shift 7
export PYTHONPATH=. MATERIALS_SEG_DATA=$HOME/donnees OMP_NUM_THREADS=1 W=$HOME/s M=$HOME/s  # labo.commun exige W et M à l'import
P=$HOME/depot/methode-affinite-contexte/.venv/bin/python
E=$HOME/s/eval; O=$E/$nom; J=$O/journaux
case ${OBJETS_REELS:-tous} in dev) objets="moka_pot minotaur buddha";; sneakers) objets=sneakers;; *) objets="moka_pot minotaur buddha sneakers";; esac
mkdir -p "$J" "$E/journaux"
t0=$(date +%s)
chrono() { echo "$1 $(($(date +%s) - t0))" >> "$O/temps.txt"; }

# Un autre réglage sous le même nom mélangerait les sorties
reglage="$lecture $sans $(sha256sum ${poids//,/ } | cut -c1-16 | tr '\n' ' ')"
[ ! -f "$O/reglage" ] || [ "$(cat "$O/reglage")" = "$reglage" ] || { echo "$nom a déjà servi avec d'autres poids ou réglages : changer de nom"; exit 1; }
echo "$reglage" > "$O/reglage"

# Relance tant que la carte est pleine : les cas déjà lus ne sont pas refaits
tenace() {
  local log=$1; shift
  for essai in $(seq 1 90); do
    "$@" > "$log" 2>&1 && return 0
    grep -q "OutOfMemoryError\|out of memory" "$log" || break
    echo "carte pleine, essai $essai : $log"; sleep 60
  done
  tail -n 15 "$log"; return 1
}
# Rasters communs à tous les réseaux, avec les mesures en plus. Une seule évaluation à la fois les fabrique
(
  flock 9
  refs() { local log=$1 s=$2; shift 2; OMP_NUM_THREADS=4 tenace "$log" $P -m labo.refs "$s" --rangs 0 --dev cuda "$@"; }
  if [ ! -f "$E/reel_refs.ok" ]; then
    for o in moka_pot minotaur buddha sneakers; do
      lot=$($P -c "import json,sys;d=json.load(open('labo/reel/poses.json'))['objets'][sys.argv[1]];print(':'.join([d['jeu'],d['tier'],','.join(map(str,d['poses'])),sys.argv[1]]))" $o)
      refs "$E/journaux/refs_$o.log" "$E/reel_refs" --lot "$lot"
    done
    touch "$E/reel_refs.ok"
  fi
  [ -f "$E/points.ok" ] || { $P -m labo.accord preparer "$E/points" "$E/reel_refs" && touch "$E/points.ok"; }
  if [ ! -f "$E/dev2_refs.ok" ]; then  # protocole E084 : les huit poses de `dev2-affinite`, photos choisies parmi elles
    lot=dev2-affinite:d8:0,8,10,13,24,73,77,83:d01_masque,d02_theiere,d03_perceuse,d04_sac,d05_bouilloire,d06_lanterne,d07_montre,d08_tambour,d09_radio,d10_manette,d11_bougeoir,d12_jarre
    pids=()
    for i in 0 1 2; do refs "$E/journaux/refs_dev2_$i.log" "$E/dev2_refs" --lot $lot --part $i/3 & pids+=($!); done
    for p in "${pids[@]}"; do wait $p; done
    touch "$E/dev2_refs.ok"
  fi
) 9> "$E/preparer.lock"
chrono rasters
# Un réseau qui lit le relief de face (E101) le dit dans ses poids. Il lui faut alors le relief des huit photos de chaque cas, pas seulement de la photo notée
face=$($P -c "import sys,torch
l=[torch.load(p,map_location='cpu',weights_only=False) for p in sys.argv[1:]]
print(int(any((x['membres'][0] if 'membres' in x else x)['config'].get('face') for x in l)))" ${poids//,/ })
faces() {  # <étape> <rasters> <faces> [--photos] : seul ce qui manque se calcule
  local etape=$1; shift
  tenace "$J/faces_$etape.log" $P -m labo.face "$@" --fils ${FILS:-4}
}
if [ "$face" = 1 ]; then
  (
    flock 9
    rangs() { local log=$1 s=$2; shift 2; OMP_NUM_THREADS=4 tenace "$log" $P -m labo.refs "$s" --rangs 1,2,3,4,5,6,7 --seules --dev cuda "$@"; }
    for o in $objets; do
      [ -f "$E/rangs_$o.ok" ] && continue
      lot=$($P -c "import json,sys;d=json.load(open('labo/reel/poses.json'))['objets'][sys.argv[1]];print(':'.join([d['jeu'],d['tier'],','.join(map(str,d['poses'])),sys.argv[1]]))" $o)
      rangs "$E/journaux/rangs_$o.log" "$E/reel_refs" --lot "$lot"
      touch "$E/rangs_$o.ok"
    done
    faces reel "$E/reel_refs" "$E/reel_faces" --photos
    if [ "${OBJETS_REELS:-tous}" != sneakers ]; then
      if [ ! -f "$E/rangs_dev2.ok" ]; then
        rangs "$E/journaux/rangs_dev2.log" "$E/dev2_refs" --lot dev2-affinite:d8:0,8,10,13,24,73,77,83:d01_masque,d02_theiere,d03_perceuse,d04_sac,d05_bouilloire,d06_lanterne,d07_montre,d08_tambour,d09_radio,d10_manette,d11_bougeoir,d12_jarre
        touch "$E/rangs_dev2.ok"
      fi
      faces dev2 "$E/dev2_refs" "$E/dev2_faces" --photos
    fi
  ) 9> "$E/preparer.lock"
  chrono faces
fi

R=$E/reel_refs
if [ "${OBJETS_REELS:-tous}" != tous ]; then  # un dossier de liens vers les seuls objets demandés
  R=$E/reel_refs_$OBJETS_REELS; mkdir -p "$R"
  for o in $objets; do ln -sf "$E"/reel_refs/${o}_* "$R/"; done
fi

D=$($P -c "import sys;print(','.join(str(x) for x in sorted({0.0,0.5,1.0,1.5,*([float(sys.argv[1])] if sys.argv[1]!='-' else [])})))" "$decalage")
plus=(); [ "$sans" = 1 ] && plus=(--sans_plus)
lire() {  # <étape> <sortie> <arguments de labo.gpu>
  local etape=$1 sortie=$2; shift 2
  [ -f "$O/$etape.ok" ] && return 0
  tenace "$J/$etape.log" $P -m labo.gpu "$sortie" "$@" --poids "$poids" --lecture "$lecture" --fils ${FILS:-4} --decalages $D "${plus[@]}"
  touch "$O/$etape.ok"
}
f_reel=; f_dev2=; f_controle=
[ "$face" != 1 ] || { f_reel="--faces $E/reel_faces"; f_dev2="--faces $E/dev2_faces"; f_controle="--faces $O/faces_controle"; }
etapes=("lire reel $O/vue --vues_de $R --lot tout --garder $f_reel")
[ "${OBJETS_REELS:-tous}" = sneakers ] || etapes+=("lire dev2 $O/dev2 --vues_de $E/dev2_refs --lot tout $f_dev2")
if [ "$controle" != - ]; then
  [ -d "$controle/rasters" ] && controle=$controle/rasters
  [ -f "$O/controle.ok" ] && [ "$(cat "$O/controle.dossier")" != "$controle" ] && rm -rf "$O/controle" "$O/controle.ok" "$O/faces_controle"
  echo "$controle" > "$O/controle.dossier"
  [ "$face" != 1 ] || faces controle "$controle" "$O/faces_controle"
  etapes+=("lire controle $O/controle --traces $controle $f_controle")
fi
libre=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | head -1)
if [ "$libre" -gt ${SEUIL_PARALLELE:-16000} ]; then
  pids=()
  for x in "${etapes[@]}"; do $x & pids+=($!); done
  for p in "${pids[@]}"; do wait $p; done
else
  for x in "${etapes[@]}"; do $x; done
fi
chrono lectures

if [ "$controle" != - ]; then
  $P -m labo.reel.evaluer choisir "$O/controle" > "$O/controle.json"
  [ "$decalage" != - ] || decalage=$($P -c "import json,sys;print(json.load(open(sys.argv[1]))['decalage'])" "$O/controle.json")
fi
echo "$decalage" > "$O/decalage"

# Une seule carte par objet, sur sa surface, au décalage retenu (SURF_DEC l'impose pour cette carte seulement)
decalage=${SURF_DEC:-$decalage}
S=$O/3d_${surface//:/_}_$decalage
if [ ! -f "$S.ok" ]; then
  if [ "$surface" = surface ]; then
    pids=()  # un processus par objet, sur processeur
    for o in $objets; do
      tenace "$J/surface_$o.log" $P -m labo.surface "$O/vue" "$R" "$S" --decalage $decalage --objets $o & pids+=($!)
    done
    for p in "${pids[@]}"; do wait $p; done
  else
    app=${surface#surface2:}; brut=$O/surface2; niveau=(); voulu=$decalage
    if [[ $app == *:auto ]]; then  # le niveau se lit sur chaque objet (`surface2 --niveau auto`), le décalage des cartes par vue ne change pas
      app=${app%:auto}; brut=$O/surface2_auto; niveau=(--niveau auto); voulu=auto
    fi
    tenace "$J/surface.log" $P -m labo.surface2 "$R" "$brut" --poids "$poids" --approches "$app" --objets ${objets// /,} --fils 8 $f_reel "${niveau[@]}" "$@"
    $P -m labo.reel.evaluer extraire "$brut/$app" "$S" $voulu
  fi
  touch "$S.ok"
fi
rm -rf "$O/3d"; ln -s "$S" "$O/3d"
chrono surface
[ -f "$E/comparaison.txt" ] || { $P -m labo.reel.evaluer comparer "$E/reel_refs" "$HOME/s/reel/refs" > "$E/comparaison.tmp" && mv "$E/comparaison.tmp" "$E/comparaison.txt"; }
cat "$E/comparaison.txt"
