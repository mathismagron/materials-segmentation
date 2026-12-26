#!/bin/bash
# E085 : le relief lu de face aide-t-il ? Fiche, critères et budget dans TRACKER.md. À lancer sur une machine louée (une L40S, 15 coeurs, 400 Go).
#
#   bash labo/e085.sh porte                                     # environ une heure. S'arrêter là si elle est fermée
#   nohup bash labo/e085.sh lots faces bras lire juger emballer > ~/e085.log 2>&1 &
#
# Chaque étape reprend où elle s'était arrêtée. Rien ne démarre après HEURES heures depuis la première commande, et un calcul en cours est coupé à cette
# limite (l'entraînement garde son état toutes les cinq minutes). Le script n'éteint pas la machine : une instance OVH arrêtée reste facturée, il faut la
# supprimer. Aucune vérité n'est lue ici, sauf les étiquettes des scènes d'entraînement et de contrôle du simulateur.
set -euo pipefail
cd "$(dirname "$0")/.."
export S="${S:-$HOME/e085}"
export MATERIALS_SEG_DATA="${MATERIALS_SEG_DATA:-$S/donnees}"
export PY="${PY:-$PWD/.venv/bin/python}" OMP_NUM_THREADS=1
export W="${W:-$S}" M="${M:-$S}"  # `labo.commun` les exige. Rien n'y est lu ici
DEPOT=Xelema/materials-segmentation
COEURS="${COEURS:-$(nproc)}" HEURES="${HEURES:-9}" PAS="${PAS:-18500}"
REEL="${REEL:-martine:d8:moka_pot martine:d8:lego martine:d8:rock martine:d4:sneakers}" POSES="${POSES:-0 10 20 30 40 50 60}"
DEV2="${DEV2:-d01_masque d02_theiere d03_perceuse d04_sac d05_bouilloire d06_lanterne d07_montre d08_tambour d09_radio d10_manette d12_jarre}" POSES2="${POSES2:-0 8 10 13 24 73 77 83}"
mkdir -p "$S" "$MATERIALS_SEG_DATA"
[ -f "$S/debut" ] || date +%s > "$S/debut"

dire() { echo "[$(date +%H:%M:%S), $((($(date +%s) - $(cat "$S/debut")) / 60)) min] $*"; }
borner() {  # lance une commande dans le temps qui reste
  local reste=$(($(cat "$S/debut") + $(printf '%.0f' "$(echo "$HEURES * 3600" | bc)") - $(date +%s)))
  if ((reste < 60)); then dire "PLAFOND de $HEURES h atteint, rien de plus ne démarre"; exit 3; fi
  timeout --signal=INT --kill-after=60 "$reste" "$@"
}
prendre() {  # motifs de fichiers du dépôt de données. Par Python : selon sa version, `hf download` ne prend qu'un motif par --include
  borner "$PY" -c "import sys; from huggingface_hub import snapshot_download as s; s(sys.argv[1], repo_type='dataset', local_dir=sys.argv[2], allow_patterns=sys.argv[3:])" "$DEPOT" "$S/hf" "$@"
}
exiger() { for f in "$@"; do [ -e "$f" ] || { dire "MANQUE $f"; exit 2; }; done; }
poids() { find "$S/hf/$1" -name "$2" | sort | head -1; }

photos() {  # photos <rangs> <jeu:tier:objet> <poses...> : une pose par coeur. --part 0/2 ne partage rien ici, il limite chaque lecture à un fil
  local rangs=$1 quoi=$2; shift 2
  printf '%s\n' "$@" | borner xargs -P "$COEURS" -I{} "$PY" -m labo.refs "$S/refs" --lot "${quoi%:*}:{}:${quoi##*:}" --rangs "$rangs" --regle reflet --seules --part 0/2
}
cas() { for x in $REEL; do IFS=: read -r _ t o <<< "$x"; for p in $POSES; do printf '%s_%s_p%02d_v8\n' "$o" "$t" "$p"; done; done; }
cas2() { for o in $DEV2; do for p in $POSES2; do printf '%s_d8_p%02d_v8\n' "$o" "$p"; done; done; }

e_poids() {
  prendre "poids/affinite-contexte/t13/*" "simulateur-e076/poids/*"
  exiger "$(poids poids/affinite-contexte/t13 '*.pt')" "$S/hf/simulateur-e076/poids/N.pt" "$S/hf/simulateur-e076/poids/N2.pt"
}

e_porte() {
  "$PY" -c "import torch; assert torch.cuda.is_available() or '$PAS' != '18500', 'pas de carte graphique'; print(torch.__version__)"
  [ -n "${SANS_RESEAU:-}" ] || {
    e_poids
    for x in $REEL; do IFS=: read -r j t o <<< "$x"; borner "$PY" -m donnees assurer "$j" "$o" --tiers "$t" --sans-verite; done
  }
  dire "photos réelles, vue à noter"
  for x in $REEL; do photos 0 "$x" $POSES; done
  cas > "$S/cas_reel.txt"
  dire "lecture par N et N2 ensemble, la version conseillée"
  borner "$PY" -m labo.gpu "$S/lectures/porte" --vues_de "$S/refs" --lot "$S/cas_reel.txt" --lecture cadres --garder --poids "$S/hf/simulateur-e076/poids/N.pt,$S/hf/simulateur-e076/poids/N2.pt"
  "$PY" -m labo.inclinaison "$S/lectures/porte" "$S/refs" --decalage 0 | tee "$S/porte.txt"
  for d in 0.0 0.5; do borner "$PY" -m labo.surface "$S/lectures/porte" "$S/refs" "$S/lectures/surface_$d" --decalage "$d"; done
}

e_lots() {
  exiger "$S/porte.txt"
  if ! grep -q "PORTE : ouverte" "$S/porte.txt" && [ -z "${FORCER:-}" ]; then dire "porte fermée : on n'entraîne pas (FORCER=1 pour passer outre, à écrire dans la fiche)"; exit 4; fi
  [ -n "${SANS_RESEAU:-}" ] || {
    (($(df --output=avail -BG "$S" | tail -1 | tr -dc 0-9) > 180)) || { dire "moins de 180 Go libres"; exit 2; }
    for l in temoin temoin_corrige controle; do
      [ -f "$S/lots/$l/fait" ] && continue
      dire "lot $l"
      prendre "simulateur-e076/$l/rasters_*" "simulateur-e076/$l/recettes*"
      mkdir -p "$S/lots/$l"
      for f in "$S/hf/simulateur-e076/$l"/rasters_*.tar.zst; do borner tar -I zstd -C "$S/lots/$l" -xf "$f"; rm "$f"; done
      touch "$S/lots/$l/fait"
    done
    if [ ! -f "$S/dev2_fait" ]; then
      dire "dev2, images seulement"
      prendre "dev2-affinite/commun.tar" "dev2-affinite/*/d8.tar"
      mkdir -p "$MATERIALS_SEG_DATA/dev2-affinite"
      for f in "$S/hf/dev2-affinite/commun.tar" "$S/hf/dev2-affinite"/*/d8.tar; do borner tar -C "$MATERIALS_SEG_DATA/dev2-affinite" -xf "$f"; rm "$f"; done
      touch "$S/dev2_fait"
    fi
    for o in $DEV2; do exiger "$MATERIALS_SEG_DATA/dev2-affinite/$o/mvps/d8/sfm.json"; done
  }
  dire "photos de dev2, puis relief de chacune des huit photos de chaque cas"
  for o in $DEV2; do photos 0,1,2,3,4,5,6,7 "dev2-affinite:d8:$o" $POSES2; done
  for x in $REEL; do photos 1,2,3,4,5,6,7 "$x" $POSES; done
}

e_faces() {
  for l in temoin temoin_corrige controle; do dire "relief de face, $l"; borner "$PY" -m labo.face "$S/lots/$l/rasters" "$S/faces/$l" --fils "$COEURS"; done
  borner "$PY" -m labo.face "$S/refs" "$S/faces/photos" --photos --fils "$COEURS"
}

bras() {  # graine, lot : la recette exacte de N et de N2 (E084), avec le relief de face en plus
  dire "bras B$1 sur $2"
  OMP_NUM_THREADS=4 borner "$PY" -m labo.apprendre "$S/bras/B$1" --depart "$(poids poids/affinite-contexte/t13 '*.pt')" --globales 8 --pas_total "$PAS" --graine "$1" --lot 12 --lr 3e-4 --chauffe 500 \
    --p_recolore 0.25 --p_aveugle 0.12 --teinte --blanc 0.12 --sobre --plan 0.2,0.45,0.2,0.15 --photo 0.7 --traces "$S/lots/$2/rasters" --part_trace 1.0 --faces "$S/faces/$2" >> "$S/bras_$1.log" 2>&1
  tail -1 "$S/bras_$1.log" | grep -q '"fin": true' || { dire "B$1 n'est pas fini, relancer l'étape"; tail -3 "$S/bras_$1.log"; exit 5; }
}
e_bras() { bras 41 temoin; bras 42 temoin_corrige; }

lire() {  # réseau, poids, options
  local n=$1 p=$2 f; shift 2
  dire "lecture de $n"
  for lot in controle reel dev2; do
    f=(); [ "$#" = 0 ] || f=(--faces "$S/faces/$([ $lot = controle ] && echo controle || echo photos)")
    if [ $lot = controle ]; then f+=(--traces "$S/lots/controle/rasters"); else f+=(--vues_de "$S/refs" --lot "$S/cas_$lot.txt"); fi
    borner "$PY" -m labo.gpu "$S/lectures/$lot/$n" --poids "$p" --lecture cadres --pas_attendus "${ATTENDUS:-$PAS}" "${f[@]}"
  done
}
e_lire() {
  cas > "$S/cas_reel.txt"; cas2 > "$S/cas_dev2.txt"
  lire N "$S/hf/simulateur-e076/poids/N.pt"; lire N2 "$S/hf/simulateur-e076/poids/N2.pt"
  lire B41 "$S/bras/B41/dernier.pt" face; lire B42 "$S/bras/B42/dernier.pt" face
}
e_juger() { "$PY" -m labo.comparer_bras "$S/lectures" --paires N:B41,N2:B42 --rasters "$S/refs" | tee "$S/jugement.txt"; }

e_emballer() {  # ce qui revient sur le PC : cartes, jugement, poids, masques de dev2 pour la note
  (cd "$S" && tar --exclude='*/lectures/*.pt' -czf retour_e085.tar.gz porte.txt jugement.txt cas_*.txt lectures bras/*/dernier.pt bras/*/journal.jsonl)
  (cd "$MATERIALS_SEG_DATA" && tar -czf "$S/masques_dev2.tar.gz" dev2-affinite/*/mvps/d8/masks)
  dire "à rapatrier : $S/retour_e085.tar.gz et $S/masques_dev2.tar.gz, puis SUPPRIMER la machine"
}

[ "$#" -gt 0 ] || { sed -n '2,10p' "$0"; exit 1; }
for e in "$@"; do declare -F "e_$e" > /dev/null || { echo "étape inconnue : $e"; exit 1; }; done
for e in "$@"; do dire "== $e"; "e_$e"; done
