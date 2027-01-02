#!/bin/bash
# La chaîne à trame sur un objet, de ses photos à sa carte 3D, sans aucune vérité.
#   bash labo/reel/chaine.sh <objet> <chaine.env> [jeu:tier:poses:objet]
# À lancer depuis le dossier de la méthode. Variables à donner : S (dossier de travail, $HOME/s car le code y range ses cartes), P (python), W (dossier des poids).
# chaine.env (voir labo/reel/chaine_*.env) :
#   NOM       nom de la chaîne, qui nomme aussi ses cartes
#   RESEAUX   réseaux physiques, poids dans $W/reseaux/<nom>.pt.   LIT_AVIS="N115:L1" : ce réseau lit aussi l'avis de cette tête
#   LUES      têtes visuelles et leurs poids, "L1:lampes/L1.pt P5:fines/P5.pt g1:base/g1.pt". Le dossier dit comment elles se lisent : plusieurs lampes, au pixel avec relief, au pixel sur des photos à lampes au miroir (`miroir/`, E209), base seule `vite/` : les poids de `fines/`, lus comme D1 a appris à les lire (768 à 1280 pixels, un seul cadrage, E232)
#   TETES     avis moyennés, "q=L1+L1b P5=P5". Le premier sert aussi au découpage en pièces
#   ESSAI, REGLAGES   avis réunis et leurs poids (json de labo.reel.moyenner, dans $W)
#   REGLES    règle du découpage en pièces, dans $W.   TRAME="trame:1" : têtes de trame et leur poids, dans $W
#   NIVEAU, CONTACT   de labo.reunir.   BORDS="t13:0.23 M1:0.55 L1:0.11 ..." : avis de la reprise des bords
#   SERRE=0.10 épreuve du décor tentée aussi sous la borne de cote, si les reflets sont les mêmes à si peu près (E198).   PIC=1 veto de la couleur du miroir entre métaux (E201).   LISSE=1 veto de la rugosité entre groupes non métalliques, lue par LINO-UniPS (E205, code et poids sous $LINO).   SOMBRE="z" : avis de TETES relus au canal le plus sombre, pour les couples que la teinture peut expliquer (E200)
#   VLM=qwen   un grand modèle de vision et langage, servi à VLM_SERVEUR (http://localhost:8011/v1), dit quelles pièces sont de la même matière. Son avis, plafonné, s'ajoute au nôtre (labo.vlm, E255). VLM_TIRAGES=3, VLM_POIDS=2, VLM_PREMIER=0 (premier tirage), VLM_MINIMUM=0.004 (plus petit groupe montré, en part de surface). VLM=appris : un modèle appris par labo.vlm_apprendre. Demande TRAME. Des réponses déjà rangées dans <version>/vlm/<VLM>/t<k>.json ne se redemandent pas
#   Une version plus simple ne donne que ce dont elle a besoin, le reste se saute. Exemples : labo/reel/chaine_t13.env, labo/reel/chaine_un_avis.env
#   POIDS="D1:1" ZERO=0   poids des avis écrits ici, au lieu d'un fichier REGLAGES
#   PIECES_DE=p9zq   les pièces d'une autre version, lue avant avec GARDER=pieces. Son nom entier s'écrit avec ses règles de lampes (`p9zq_l60m12`)
#   PIECES_PAR=D1   découpe les pièces avec ce seul réseau à la place de t13 et de M1, et la première tête de TETES (E238)
#   VOTE=5   pas de pièces : la partition votée de labo.reel.pile, en tant de tirages.   REFLETS=1   réunit à la fin les groupes au même reflet (labo.reflets)
#   SANS_ENVERS=1   mesures lues telles quelles, sans retirer l'envers des parois. BORDS vide : contours laissés tels quels. TRAME, CONTACT, SERRE, PIC vides : éteints
#   GRIS="P9g:P9.pt" SANS_COULEUR="D1g:D1c:P9g"   relit les têtes sur les photos dont chaque pièce est repeinte en gris, puis un réseau sans couleur de base avec ces avis (labo.gris, E243). À nommer dans TETES et BORDS
#   JETONS=60   mesures avec un jeton par lampe, et le reste sur les lampes proches (labo.jetons, E232)
#   LAMPES_ANGLE=60 LAMPES_MIN=12   aucune lampe à plus de 60 degrés de la caméra, sauf s'il en reste moins de 12 (affinite_contexte.lecture). Aussi dans l'environnement
#   Ces deux règles changent toutes les mesures. Le nom de la chaîne et le dossier de travail les portent donc : finale_l60m12/<objet>, cartes/<NOM>_l60m12_<objet>_b
# Options : CARTE (part de la mémoire de la carte, 0.95), FILS (4), ENVERS=0 (maillage fermé : pas d'envers de paroi à retirer), GARDER=1 (garde les fichiers lourds), GARDER=pieces (garde seulement de quoi servir PIECES_DE)
#   NOMMER=1   dit seulement le nom entier de la chaîne et son dossier, sans rien lire
#   A_PART=loin   un même nom d'objet lu sur d'autres photos (autre MATERIALS_SEG_DATA) : dossier de travail et cartes à part, comme pour une règle de lampes
# Une étape complète ne se refait pas : on compte ses fichiers. Sortie : $S/cartes/<NOM>_<objet>_b/<essai>/<objet>/3d, écrite aussi dans <dossier de la version>/carte.txt une fois finie
set -u; o=$1; unset VLM GRIS SANS_COULEUR DOUTE IDENTIQUE SERRE PIC LISSE SOMBRE PIECES_DE PIECES_PAR VOTE REFLETS SANS_ENVERS ZRESEAUX REGLAGES POIDS ZERO TRAME LIT_AVIS; RESEAUX=; LUES=; TETES=; BORDS=; CONTACT=0; NIVEAU=0; . "$2"
s=${A_PART:+_$A_PART}  # tout ce qui change les mesures change aussi le nom et le dossier de travail
case ${JETONS:-0} in 0) unset JETONS;; *) export JETONS; s+=_j$JETONS;; esac
case ${LAMPES_ANGLE:-0} in 0) unset LAMPES_ANGLE LAMPES_MIN;; *) export LAMPES_ANGLE LAMPES_MIN=${LAMPES_MIN:-12}; s+=_l${LAMPES_ANGLE}m$LAMPES_MIN;; esac
NOM+=$s; T=$S/finale$s/$o
G=$T; [ -z "${SANS_ENVERS:-}" ] || { T=$S/finale${s}_brut/$o; ENVERS=0; }
X=$T/$NOM; [ -z "${NOMMER:-}" ] || { echo "$NOM $X"; exit 0; }
if [ $G != $T ]; then  # mêmes mesures brutes et mêmes photos que les autres versions, lectures à part
  for d in brut photos; do mkdir -p "$G/$d" "$T"; ln -sfn "$G/$d" "$T/$d"; done
fi
F=${FILS:-4}; C=$S/cartes; mkdir -p "$T" "$X" "$S/journaux"; t0=$(date +%s)
refuser() { echo "ECHEC $o $NOM : $*"; exit 1; }
[ -n "${POIDS:-}" ] && { x=; for y in $POIDS; do x+="${x:+, }\"${y%:*}\": ${y##*:}"; done; echo "{\"$ESSAI\": {\"poids\": {$x}, \"zero\": ${ZERO:-0}}}" > "$X/reglages.json"; R=$X/reglages.json; } || R=$W/${REGLAGES:?poids des avis absents : donner REGLAGES ou POIDS}
Y=$X  # où sont les pièces
if [ -n "${PIECES_DE:-}" ]; then
  q=$PIECES_DE; r=; while [[ $q =~ ^(.+)(_j[0-9.]+|_l[0-9.]+m[0-9]+)$ ]]; do q=${BASH_REMATCH[1]}; r=${BASH_REMATCH[2]}$r; done
  r=${A_PART:+_$A_PART}$r; Y=$S/finale$r/$o/$q$r
  [ -e "$Y/$o.pt" ] && [ -e "$Y/sortie/$o/3d/${o}_surface.npz" ] || refuser "pièces de $PIECES_DE absentes de $Y. Lire d'abord cette version avec GARDER=pieces"
elif [ -n "${PIECES_PAR:-}" ]; then [ -n "$TETES" ] && [[ " $RESEAUX " == *" $PIECES_PAR "* ]] || refuser "PIECES_PAR=$PIECES_PAR demande TETES, et ce réseau dans RESEAUX"
elif [ -z "${VOTE:-}" ]; then [ -n "$TETES" ] && [[ " $RESEAUX " == *" t13 "* && " $RESEAUX " == *" M1 "* ]] || refuser "découper des pièces demande TETES, et t13 et M1 dans RESEAUX. Sinon donner PIECES_DE ou VOTE"; fi
rm -f "$X/carte.txt"  # elle se réécrit à la fin : une lecture coupée en route ne laisse pas croire à une carte finie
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
[ -z "$LUES$BORDS" ] && { [ $Y != $X ] || [ -n "${VOTE:-}" ]; } || etape photos "$T/photos/${o}_*__0.npz" $V $P -m labo.lampes reel $T/brut $T/photos --lot "$l"
if [ "${ENVERS:-1}" = 1 ]; then  # un scan sans intérieur montre le dos de ses faces par les ouvertures (E161)
  mkdir -p $T/envers $T/refs
  etape envers "$T/envers/${o}_*__0.npy" $V $P -W ignore -m labo.envers mesurer $T/brut $T/envers --objets $o --fils 1
  etape nettoyer "$T/refs/${o}_*__0.pt" $V $P -W ignore -m labo.envers nettoyer $T/brut $T/envers $T/refs --objets $o --fils 1
else [ -L $T/refs ] || rm -rf $T/refs; ln -sfn $T/brut $T/refs; fi  # un dossier laissé par un essai d'avant recevrait le lien au lieu d'être remplacé
mkdir -p $S/e102/refs; for f in $T/refs/${o}_*__0.pt; do ln -sfn "$(realpath $f)" $S/e102/refs/$(basename $f); done  # le découpage et les bords cherchent les mesures là
# 2. Ce qu'en disent les têtes et les réseaux
[[ " $LUES" != *:miroir/* ]] || etape photosM "$T/photosM/${o}_*__0.npz" $V $P -m labo.lampes reel $T/brut $T/photosM --miroir --lot "$l"
for x in $LUES; do n=${x%%:*}; t=${x#*:}; Q=$T/photos
  case ${t%%/*} in base) c="labo.tete_lampes anciennes"; y="--lampes base";; fines) c="labo.tete_fine decrire"; y="--rasters $T/refs";; vite) t=fines/${t#*/}; c="labo.tete_fine decrire"; y="--rasters $T/refs --cote 768-1280 --essais 1";; miroir) c="labo.tete_fine decrire"; y="--rasters $T/refs"; Q=$T/photosM;; *) c="labo.tete_lampes decrire"; y=;; esac
  set -- $c; etape $n "$T/avis/$n/${o}_*__0.npz" $V $P -W ignore -m $1 $2 $Q $T/avis/$n --tete $W/$t $y; done
for r in $RESEAUX; do x=cadres; [ $r != t13 ] || x=e045; G=(); for y in ${LIT_AVIS:-}; do [ ${y%%:*} != $r ] || G=(--faces $T/avis/${y#*:}); done
  etape $r "$T/lectures/$r/lectures/${o}_*_v8.pt" $V $P -m labo.gpu $T/lectures/$r --vues_de $T/refs --lot tout --garder --poids $W/reseaux/$r.pt --lecture $x --fils $F --decalages 0.0,0.5,1.0,1.5 "${G[@]}"; done
if [ -z "${ZRESEAUX+x}" ]; then ZRESEAUX=; [ $Y != $X ] || [ -n "${VOTE:-}" ] || ZRESEAUX=${PIECES_PAR:-"t13 M1"}; for x in $BORDS; do x=${x%%:*}; [[ " $RESEAUX " != *" $x "* || " $ZRESEAUX " == *" $x "* ]] || ZRESEAUX+=" $x"; done; fi
for r in $ZRESEAUX; do G=(); for y in ${LIT_AVIS:-}; do [ ${y%%:*} != $r ] || G=(--faces $T/avis/${y#*:}); done
  etape z$r "$T/z/$r/${o}_*__0.npz" $V $P -m labo.exporter_z $T/refs $T/z/$r --poids $W/reseaux/$r.pt --sauf aucun "${G[@]}"; done  # le découpage et les bords les lisent
avis_des_tetes() { A=(); local x y d; for x in $TETES; do d=; for y in $(echo ${x#*=} | tr + ' '); do [ -d $X/avis/$y ] && d+=+$X/avis/$y || d+=+$T/avis/$y; done; A+=("${x%%=*}=${d#+}"); done; }; avis_des_tetes
avis_des_bords() { B=(); local x n d; for x in $BORDS; do n=${x%%:*}; for d in $T/z/$n $X/avis/$n $T/avis/$n; do [ ! -d $d ] || break; done; B+=("$d:${x#*:}"); done; }; avis_des_bords
# 3. Les pièces
if [ $Y = $X ] && [ -z "${VOTE:-}" ]; then
z1=t13; z2=M1; if [ -n "${PIECES_PAR:-}" ]; then z1=$PIECES_PAR; z2=$PIECES_PAR; [ -e $T/lectures/t13 ] || ln -sfn $PIECES_PAR $T/lectures/t13; fi  # un seul réseau tient la place des deux (E238). Le découpage cherche la liste des vues dans `lectures/t13`
etape masques "$T/masques/${o}_*_base.npz" $V $P -W ignore -m labo.pieces3d masques $T/masques --photos $T/photos --lectures $T/lectures --objets $o
etape preparer "$X/$o.pt" 1 $P -W ignore -m labo.pieces3d preparer $X --tetes "${A[0]}" --reseaux t13=$T/z/$z1 M1=$T/z/$z2 --photos $T/photos --masques $T/masques --lectures $T/lectures --sans_verite --dev cpu --objets $o
etape decouper "$X/sortie/$o/3d/${o}_surface.npz" 1 $P -W ignore -m labo.pieces3d decouper $X $W/$REGLES $X/sortie --dev cpu --objets $o
fi
if [ -n "${GRIS:-}" ]; then  # les mêmes photos, chaque pièce repeinte du même gris (labo.gris, E243). Ces avis dépendent des pièces : ils se rangent avec la version
  etape gris "$X/photosG/${o}_*__0.npz" $V $P -W ignore -m labo.gris $Y/sortie $T/photos $X/photosG --objets $o
  for x in $GRIS; do etape ${x%%:*} "$X/avis/${x%%:*}/${o}_*__0.npz" $V $P -W ignore -m labo.tete_fine decrire $X/photosG $X/avis/${x%%:*} --tete $W/fines/${x#*:} --rasters $T/refs --cote 768-1280 --essais 1; done
  for x in ${SANS_COULEUR:-}; do IFS=: read -r n r y <<< "$x"; etape $n "$X/avis/$n/${o}_*__0.npz" $V $P -m labo.exporter_z $T/refs $X/avis/$n --poids $W/reseaux/$r.pt --sauf aucun --essais 3 --faces $X/avis/$y --sans couleur; done
  avis_des_tetes; avis_des_bords
fi
if [ -n "${TRAME:-}" ]; then  # la trame des mêmes pièces par les mêmes têtes ne se relit pas
  t=$X/trame; [ $Y = $X ] || [ "$(cat $Y/trame/tetes.txt 2>/dev/null)" != "${TRAME%:*}" ] || t=$Y/trame
  etape trame "$t/$o.npz" 1 env CUDA_VISIBLE_DEVICES= $P -W ignore -m labo.trame decrire $Y/sortie $t --rasters $T/refs --tetes $W/${TRAME%:*}/*.pt --objets $o --dev cpu --fils 1; mkdir -p $t; echo "${TRAME%:*}" > $t/tetes.txt; Z=$t
fi
# 4. Les matières, puis les bords
if [ -n "${VOTE:-}" ]; then  # la partition votée, sans pièces ni trame ni décor : la carte des témoins à un seul réseau (E140)
  e=$ESSAI; [ "$NIVEAU" = 0 ] || e+="@$NIVEAU"; f=b; [ -z "${REFLETS:-}" ] || f=f
  rm -rf "$C/${NOM}_$o/$e/$o" "$C/${NOM}_${o}_b/$e/$o" "$C/${NOM}_${o}_f/$e/$o"; N=(); [ -z "$TETES" ] || N=(--tetes "${A[@]}")
  etape reunir "$C/${NOM}_$o/$e/$o/3d/${o}_*_v8.npz" $V $P -W ignore -m labo.reel.pile $R $C/${NOM}_$o --essais "$ESSAI" "${N[@]}" --decalages=$NIVEAU --tirages $VOTE --objets $o --lectures $T/lectures --refs $T/refs --sans_note ${TETES:+--bords}
else
e="$ESSAI"; TR=(); [ "$CONTACT" = 0 ] || e+="_contact$CONTACT"; [ -z "${TRAME:-}" ] || { e+="_trame${TRAME##*:}"; TR=(--trame $Z:${TRAME##*:}); }; PLUS=()
NAP=$T/nappes; [ -n "$RESEAUX" ] || [ -e $NAP/$o.pt ] || NAP=$(dirname $Y)/nappes  # sans réseau physique, les points de surface viennent de la version qui a fait les pièces
[ -n "$RESEAUX" ] || [ -e $NAP/$o.pt ] || refuser "aucun réseau physique dans cette version, et aucun point de surface déjà tiré ($NAP/$o.pt)"
reunir() { local s=$1; shift; $P -W ignore -m labo.reunir faire $Y $R $s --essai "$ESSAI" --decoupe $Y/sortie --rasters $T/refs --nappes $NAP --lectures $T/lectures --niveaux=$NIVEAU --contact $CONTACT "${TR[@]}" --sans_verite --objets $o --fils 1 "$@"; }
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
if [ -n "${PIC:-}" ]; then etape pic "$X/pic/$o.npz" 1 $P -W ignore -m labo.pic lire $Y/sortie $X/pic --rasters $T/refs --lot "$l" --fils $F; PLUS+=(--pic $X/pic); e+=_pic; fi
if [ -n "${LISSE:-}" ]; then
  etape rugosite "$T/rugosite/${o}_*__0.npz" $V $P -W ignore -m labo.pbr_lampes lire $T/refs $T/rugosite --lot "$l"
  etape lisse "$X/lisse/$o.npz" 1 $P -W ignore -m labo.pbr_lampes groupes $Y/sortie $T/rugosite $X/lisse --objets $o; PLUS+=(--lisse $X/lisse); e+=_lisse
fi
if [ -n "${SERRE:-}" ]; then PLUS+=(--serre $SERRE); e+=_serre; fi
if [ -n "${IDENTIQUE:-}" ]; then PLUS+=(--identique $IDENTIQUE); e+=_identique; fi  # même avis, même teinte, même reflet : réunis quel que soit le niveau (E248)
if [ -n "${DOUTE:-}" ]; then PLUS+=(--doute $DOUTE); e+=_doute$DOUTE; fi  # D1 compte moins là où une pièce brille (E251)
[ "$NIVEAU" = 0 ] || e+="@$NIVEAU"; rm -rf "$C/${NOM}_$o/$e/$o" "$C/${NOM}_${o}_b/$e/$o"
etape reunir "$C/${NOM}_$o/$e/$o/3d/${o}_*_v8.npz" $V reunir $C/${NOM}_$o --tetes "${A[@]}" "${PLUS[@]}"
if [ -n "${VLM:-}" ]; then  # un grand modèle de vision et langage réunit les pièces (labo.vlm, E255)
  m="$C/${NOM}_$o/mesures/$ESSAI/$o.pt"; L=(); for k in $(seq ${VLM_PREMIER:-0} $((${VLM_PREMIER:-0} + ${VLM_TIRAGES:-3} - 1))); do L+=($X/vlm/t$k)
    etape planches$k "$X/vlm/t$k/consigne.txt" 1 $P -W ignore -m labo.vlm planches "$m" $T $X/vlm/t$k --trame $Z --tirage $k ${VLM_MINIMUM:+--minimum $VLM_MINIMUM}; done
  if [ $VLM = appris ]; then c="labo.vlm_apprendre repondre"; y=npz; else c="labo.vlm demander"; y=json; fi
  etape reponses "$X/vlm/$VLM/t*.$y" ${VLM_TIRAGES:-3} $P -m $c "${L[@]}" --sortie $X/vlm/$VLM --modele $VLM --serveur ${VLM_SERVEUR:-http://localhost:8011/v1}
  n=$e; e=${e/_doute$DOUTE/_doute${DOUTE}_vlm${VLM_POIDS:-2}}; [ $n != $e ] || refuser "VLM demande DOUTE"; rm -rf "$C/${NOM}_$o/$e/$o" "$C/${NOM}_${o}_b/$e/$o"
  etape reunirV "$C/${NOM}_$o/$e/$o/3d/${o}_*_v8.npz" $V reunir $C/${NOM}_$o --tetes "${A[@]}" "${PLUS[@]}" --vlm "$X/vlm/$VLM:${VLM_POIDS:-2}:$(IFS=,; echo "${L[*]}")"
fi
f=b
fi
if [ -n "$BORDS" ]; then etape bords "$C/${NOM}_${o}_b/$e/$o/3d/${o}_*_v8.npz" $V $P -W ignore -m labo.reel.frontieres reprendre "${NOM}_$o:$e" ${NOM}_${o}_b --avis "${B[@]}" --objets $o --photos $T/photos --sans_note --fils 1
else mkdir -p "$C/${NOM}_${o}_b/$e/$o"; cp -r "$C/${NOM}_$o/$e/$o/3d" "$C/${NOM}_${o}_b/$e/$o/"; fi
[ $f = b ] || etape reflets "$C/${NOM}_${o}_f/$e/$o/3d/${o}_*_v8.npz" $V $P -W ignore -m labo.reflets "${NOM}_${o}_b:$e" ${NOM}_${o}_f --objets $o --rasters $T/refs --sans_note
case ${GARDER:-} in "") rm -rf $T/z $X/photosG $X/avis $X/$o.pt "$C/${NOM}_$o/mesures" "$C/${NOM}N_$o";; pieces) rm -rf $T/z "$C/${NOM}_$o/mesures" "$C/${NOM}N_$o";; esac
echo "$C/${NOM}_${o}_$f/$e/$o/3d" > $X/carte.txt
echo "$(date +%T) $o fini en $(($(date +%s) - t0)) s : $C/${NOM}_${o}_$f/$e/$o/3d"
