#!/bin/bash
# La chaîne à trame sur un objet, de ses photos à sa carte 3D, sans aucune vérité.
#   bash labo/reel/chaine.sh <objet> <chaine.env> [jeu:tier:poses:objet]
# À lancer depuis le dossier de la méthode. Variables à donner : S (dossier de travail, $HOME/s car le code y range ses cartes), P (python), W (dossier des poids).
# chaine.env (voir labo/reel/chaine_*.env) :
#   NOM       nom de la chaîne, qui nomme aussi ses cartes
#   RESEAUX   réseaux physiques, poids dans $W/reseaux/<nom>.pt.   LIT_AVIS="N115:L1" : ce réseau lit aussi l'avis de cette tête
#   LUES      têtes visuelles et leurs poids, "L1:lampes/L1.pt P5:fines/P5.pt g1:base/g1.pt". Le dossier dit comment elles se lisent : plusieurs lampes, au pixel avec relief, au pixel sur des photos à lampes au miroir (`miroir/`, E209), base seule
#   TETES     avis moyennés, "q=L1+L1b P5=P5". Le premier sert aussi au découpage en pièces
#   ESSAI, REGLAGES   avis réunis et leurs poids (json de labo.reel.moyenner, dans $W)
#   REGLES    règle du découpage en pièces, dans $W.   TRAME="trame:1" : têtes de trame et leur poids, dans $W
#   NIVEAU, CONTACT   de labo.reunir.   BORDS="t13:0.23 M1:0.55 L1:0.11 ..." : avis de la reprise des bords
#   SERRE=0.10 épreuve du décor tentée aussi sous la borne de cote, si les reflets sont les mêmes à si peu près (E198).   PIC=1 veto de la couleur du miroir entre métaux (E201).   LISSE=1 veto de la rugosité entre groupes non métalliques, lue par LINO-UniPS (E205, code et poids sous $LINO).   SOMBRE="z" : avis de TETES relus au canal le plus sombre, pour les couples que la teinture peut expliquer (E200)
# Options : CARTE (part de la mémoire de la carte, 0.95), FILS (4), ENVERS=0 (maillage fermé : pas d'envers de paroi à retirer), GARDER=1 (garde les fichiers lourds)
# Une étape complète ne se refait pas : on compte ses fichiers. Sortie : $S/cartes/<NOM>_<objet>_b/<essai>/<objet>/3d
set -u; o=$1; unset SERRE PIC LISSE SOMBRE; . "$2"; T=$S/finale/$o; X=$T/$NOM; F=${FILS:-4}; C=$S/cartes; mkdir -p "$T" "$X" "$S/journaux"; t0=$(date +%s)
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True,per_process_memory_fraction:${CARTE:-0.95} OMP_NUM_THREADS=$F
etape() { # <nom> <motif des fichiers attendus> <nombre> <commande...>
  local n=$1 m=$2 k=$3 d=$(date +%s) j=$S/journaux/${NOM}_${1}_$o.log; shift 3
  [ "$(ls -d $m 2>/dev/null | wc -l)" -lt "$k" ] || return 0
  "$@" > "$j" 2>&1; local s=$?
  [ $s = 0 ] && [ "$(ls -d $m 2>/dev/null | wc -l)" -ge "$k" ] && echo "$(date +%T) $o $n $(($(date +%s) - d)) s" || { echo "ECHEC $o $n"; tail -5 "$j"; exit 1; }
}
# 1. Ce que voit l'objet : ses mesures par cellule et ses photos
l=${3:-$($P -c "import json,sys;d=json.load(open('labo/reel/poses.json'))['objets'][sys.argv[1]];print(':'.join([d['jeu'],d['tier'],','.join(map(str,d['poses'])),sys.argv[1]]))" $o)} || exit 1
V=$(echo "$l" | cut -d: -f3 | tr , '\n' | wc -l)
etape refs "$T/brut/${o}_*__0.pt" $V $P -m labo.refs $T/brut --rangs 0 --dev cuda --lot "$l"
etape photos "$T/photos/${o}_*__0.npz" $V $P -m labo.lampes reel $T/brut $T/photos --lot "$l"
if [ "${ENVERS:-1}" = 1 ]; then  # un scan sans intérieur montre le dos de ses faces par les ouvertures (E161)
  mkdir -p $T/envers $T/refs
  etape envers "$T/envers/${o}_*__0.npy" $V $P -W ignore -m labo.envers mesurer $T/brut $T/envers --objets $o --fils 1
  etape nettoyer "$T/refs/${o}_*__0.pt" $V $P -W ignore -m labo.envers nettoyer $T/brut $T/envers $T/refs --objets $o --fils 1
else [ -L $T/refs ] || rm -rf $T/refs; ln -sfn $T/brut $T/refs; fi  # un dossier laissé par un essai d'avant recevrait le lien au lieu d'être remplacé
mkdir -p $S/e102/refs; for f in $T/refs/${o}_*__0.pt; do ln -sfn "$(realpath $f)" $S/e102/refs/$(basename $f); done  # le découpage et les bords cherchent les mesures là
# 2. Ce qu'en disent les têtes et les réseaux
[[ " $LUES" != *:miroir/* ]] || etape photosM "$T/photosM/${o}_*__0.npz" $V $P -m labo.lampes reel $T/brut $T/photosM --miroir --lot "$l"
for x in $LUES; do n=${x%%:*}; t=${x#*:}; Q=$T/photos
  case ${t%%/*} in base) c="labo.tete_lampes anciennes"; y="--lampes base";; fines) c="labo.tete_fine decrire"; y="--rasters $T/refs";; miroir) c="labo.tete_fine decrire"; y="--rasters $T/refs"; Q=$T/photosM;; *) c="labo.tete_lampes decrire"; y=;; esac
  set -- $c; etape $n "$T/avis/$n/${o}_*__0.npz" $V $P -W ignore -m $1 $2 $Q $T/avis/$n --tete $W/$t $y; done
for r in $RESEAUX; do x=cadres; [ $r != t13 ] || x=e045; G=(); for y in ${LIT_AVIS:-}; do [ ${y%%:*} != $r ] || G=(--faces $T/avis/${y#*:}); done
  etape $r "$T/lectures/$r/lectures/${o}_*_v8.pt" $V $P -m labo.gpu $T/lectures/$r --vues_de $T/refs --lot tout --garder --poids $W/reseaux/$r.pt --lecture $x --fils $F --decalages 0.0,0.5,1.0,1.5 "${G[@]}"; done
for r in t13 M1; do etape z$r "$T/z/$r/${o}_*__0.npz" $V $P -m labo.exporter_z $T/refs $T/z/$r --poids $W/reseaux/$r.pt --sauf aucun; done  # le découpage et les bords les lisent
A=(); for x in $TETES; do d=; for y in $(echo ${x#*=} | tr + ' '); do d=$d+$T/avis/$y; done; A+=("${x%%=*}=${d#+}"); done
B=(); for x in $BORDS; do n=${x%%:*}; [ -d $T/z/$n ] && B+=("$T/z/$n:${x#*:}") || B+=("$T/avis/$n:${x#*:}"); done
# 3. Les pièces
etape masques "$T/masques/${o}_*_base.npz" $V $P -W ignore -m labo.pieces3d masques $T/masques --photos $T/photos --lectures $T/lectures --objets $o
etape preparer "$X/$o.pt" 1 $P -W ignore -m labo.pieces3d preparer $X --tetes "${A[0]}" --reseaux t13=$T/z/t13 M1=$T/z/M1 --photos $T/photos --masques $T/masques --lectures $T/lectures --sans_verite --dev cpu --objets $o
etape decouper "$X/sortie/$o/3d/${o}_surface.npz" 1 $P -W ignore -m labo.pieces3d decouper $X $W/$REGLES $X/sortie --dev cpu --objets $o
etape trame "$X/trame/$o.npz" 1 env CUDA_VISIBLE_DEVICES= $P -W ignore -m labo.trame decrire $X/sortie $X/trame --rasters $T/refs --tetes $W/${TRAME%:*}/*.pt --objets $o --dev cpu --fils 1
# 4. Les matières, puis les bords
e="${ESSAI}_contact${CONTACT}_trame${TRAME##*:}"; PLUS=()
reunir() { local s=$1; shift; $P -W ignore -m labo.reunir faire $X $W/$REGLAGES $s --essai "$ESSAI" --decoupe $X/sortie --rasters $T/refs --nappes $T/nappes --lectures $T/lectures --niveaux=$NIVEAU --contact $CONTACT --trame $X/trame:${TRAME##*:} --sans_verite --objets $o --fils 1 "$@"; }
if [ -n "${SOMBRE:-}" ]; then  # les mêmes têtes sur les mêmes photos, réduites à leur couche la plus sombre
  etape vives "$T/vives/${o}_*__0.npz" $V $P -m labo.lampes reel $T/brut $T/vives --vive --lot "$l"
  etape sombres "$T/sombres/${o}_*__0.npz" $V $P -W ignore -m labo.sombre photos $T/photos $T/sombres --objets $o --fils $F
  N=(); for x in "${A[@]}"; do [ ${x%%=*} != $SOMBRE ] && N+=("$x") || { N+=("${x//\/avis\//\/sombre\/}"); M=${x#*=}; }; done
  for x in $LUES; do n=${x%%:*}; t=${x#*:}; [[ +$M+ == *"/avis/$n+"* ]] || continue
    case ${t%%/*} in base) c="labo.tete_lampes anciennes"; y="--lampes base";; fines) c="labo.tete_fine decrire"; y="--rasters $T/refs";; *) c="labo.tete_lampes decrire"; y=;; esac
    set -- $c; etape ${n}N "$T/sombre/$n/${o}_*__0.npz" $V $P -W ignore -m $1 $2 $T/sombres $T/sombre/$n --tete $W/$t $y; done
  etape ordinaire "$C/${NOM}_$o/mesures/$ESSAI/$o.pt" 1 reunir $C/${NOM}_$o --tetes "${A[@]}"
  etape sombre "$C/${NOM}N_$o/mesures/$ESSAI/$o.pt" 1 reunir $C/${NOM}N_$o --tetes "${N[@]}"
  etape teinture "$X/teinture/$o.npz" 1 $P -W ignore -m labo.sombre substituer "$C/${NOM}_$o/mesures/$ESSAI" "$C/${NOM}N_$o/mesures/$ESSAI" $X/teinture --vives $T/vives --objets $o --fils 1
  PLUS+=(--plus $X/teinture:1); e+=_plus1
fi
if [ -n "${PIC:-}" ]; then etape pic "$X/pic/$o.npz" 1 $P -W ignore -m labo.pic lire $X/sortie $X/pic --rasters $T/refs --lot "$l" --fils $F; PLUS+=(--pic $X/pic); e+=_pic; fi
if [ -n "${LISSE:-}" ]; then
  etape rugosite "$T/rugosite/${o}_*__0.npz" $V $P -W ignore -m labo.pbr_lampes lire $T/refs $T/rugosite --lot "$l"
  etape lisse "$X/lisse/$o.npz" 1 $P -W ignore -m labo.pbr_lampes groupes $X/sortie $T/rugosite $X/lisse --objets $o; PLUS+=(--lisse $X/lisse); e+=_lisse
fi
if [ -n "${SERRE:-}" ]; then PLUS+=(--serre $SERRE); e+=_serre; fi
[ "$NIVEAU" = 0 ] || e+="@$NIVEAU"; rm -rf "$C/${NOM}_$o/$e/$o" "$C/${NOM}_${o}_b/$e/$o"
etape reunir "$C/${NOM}_$o/$e/$o/3d/${o}_*_v8.npz" $V reunir $C/${NOM}_$o --tetes "${A[@]}" "${PLUS[@]}"
etape bords "$C/${NOM}_${o}_b/$e/$o/3d/${o}_*_v8.npz" $V $P -W ignore -m labo.reel.frontieres reprendre "${NOM}_$o:$e" ${NOM}_${o}_b --avis "${B[@]}" --objets $o --photos $T/photos --sans_note --fils 1
[ -n "${GARDER:-}" ] || rm -rf $T/z $X/$o.pt "$C/${NOM}_$o/mesures" "$C/${NOM}N_$o"
echo "$(date +%T) $o fini en $(($(date +%s) - t0)) s : $C/${NOM}_${o}_b/$e/$o/3d"
