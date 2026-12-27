#!/bin/bash
# Évalue un réseau en une commande, depuis le PC, dans methode-affinite-contexte :
#   bash labo/reel/evaluer.sh <nom> <poids,séparés> --controle <dossier de la machine> [--sans_plus]
# Un poids : un fichier du PC (copié), un chemin de la machine (~/... ou /home/...), ou un nom de ~/s/poids (N pour N.pt).
#   --controle : scènes simulées de contrôle (rasters `9*.pt`), le décalage y est choisi (ARI moyen le plus haut, règle d'E084)
#   --decalage : décalage imposé, à la place ou par-dessus les scènes de contrôle
#   --lecture cadres|e045 (défaut cadres)
#   --objets dev : les trois objets de développement. --objets sneakers : la preuve finale seule (ni `dev2` ni contrôle), une seule fois, à la fin
#   --surface surface|surface2:<approche>[:auto] (défaut surface), avec --surface_args "..." et --surface_decalage x pour surface2.
#     `:auto` : le niveau de décision de la carte se lit sur chaque objet, ex. --surface surface2:a1:auto
# Les rasters sont gardés dans ~/s/eval (reel_refs, dev2_refs) : si l'extraction, `descripteurs` ou `mesures2` changent leurs valeurs,
# effacer ces deux dossiers, `points` et les fichiers ~/s/eval/*.ok.
# Résumé : $MATERIALS_SEG_DATA/e085/eval/<nom>/resume.json et resume.txt. Le calcul tourne détaché sur la machine.
set -e
nom=${1:?nom}; poids=${2:?poids}; shift 2
controle=-; decalage=-; lecture=cadres; surface=surface; sans=0; sargs=""; sdec=""; objets=tous
while [ $# -gt 0 ]; do
  case $1 in
    --controle) controle=$2; shift 2;;
    --decalage) decalage=$2; shift 2;;
    --lecture) lecture=$2; shift 2;;
    --surface) surface=$2; shift 2;;
    --surface_args) sargs=$2; shift 2;;
    --surface_decalage) sdec=$2; shift 2;;
    --sans_plus) sans=1; shift;;
    --objets) objets=$2; shift 2;;
    *) echo "argument inconnu : $1"; exit 1;;
  esac
done
[ $controle != - ] || [ $decalage != - ] || { echo "il faut --controle ou --decalage"; exit 1; }
[ $sans = 0 ] || { nom=${nom}_sans_plus; [ "$surface" = surface ] || { echo "surface2 n'a pas de --sans_plus"; exit 1; }; }
[ $objets != sneakers ] || nom=${nom}_sneakers
export OBJETS_REELS=$objets
: "${MATERIALS_SEG_DATA:=D:/materials-seg-data}"; export MATERIALS_SEG_DATA
cd "$(dirname "$0")/../.."
. "$MATERIALS_SEG_DATA/e085/reel/config.sh"  # PY, SOCLE, SSH
ssh_() { bash "$SSH" "$@"; }
export PYTHONPATH="$SOCLE;." PYTHONUTF8=1
"$PY" -c "import donnees.notation" || { echo "SOCLE sans donnees.notation : $SOCLE"; exit 1; }
t0=$(date +%s)
E="$MATERIALS_SEG_DATA/e085/eval"; L="$E/$nom"; mkdir -p "$L"

# Code et poids sur la machine
tar cf - --exclude=__pycache__ labo affinite_contexte | ssh_ "mkdir -p ~/a_eval/methode-affinite-contexte ~/s/eval/poids ~/s/eval/travaux && tar xf - -C ~/a_eval/methode-affinite-contexte"
distants=""; i=0
for w in ${poids//,/ }; do
  i=$((i + 1))
  if [ -f "$w" ]; then
    d="\$HOME/s/eval/poids/${nom}_$i.pt"
    somme=$(sha256sum "$w" | cut -d' ' -f1)
    [ "$(ssh_ "sha256sum $d 2>/dev/null | cut -d' ' -f1")" = "$somme" ] || ssh_ "cat > $d" < "$w"
  else
    case $w in "~/"*) d="\$HOME/${w:2}";; /*) d=$w;; *) d="\$HOME/s/poids/$w.pt";; esac
  fi
  distants="$distants,$d"
done
distants=${distants#,}
case $controle in "~/"*) controle="\$HOME/${controle:2}";; esac

T="\$HOME/s/eval/travaux/$nom"
if [ "$(ssh_ "test -f $T.pid && kill -0 \$(cat $T.pid) 2>/dev/null && echo oui" || true)" = oui ]; then
  echo "une évaluation de $nom tourne déjà sur la machine, on l'attend"
else
  ssh_ "rm -f $T.fini; cat > $T.sh" <<EOF
cd ~/a_eval/methode-affinite-contexte && OBJETS_REELS=$objets SURF_DEC=$sdec bash labo/reel/evaluer_machine.sh $nom $distants $lecture $controle $decalage $surface $sans $sargs
EOF
  ssh_ "setsid nohup bash -c 'bash $T.sh; echo \$? > $T.fini' > $T.log 2>&1 < /dev/null & echo \$! > $T.pid"
fi
until code=$(ssh_ "cat $T.fini" 2>/dev/null) && [ -n "$code" ]; do sleep 20; done
[ "$code" = 0 ] || { ssh_ "tail -n 20 $T.log"; exit 1; }

# Cartes rapatriées, puis notes sur le PC (la vérité ne va pas sur la machine)
rm -rf "$L/dev2" "$L/vue" "$L/3d"
ssh_ "cd ~/s/eval/$nom && tar cf - --dereference \$(ls dev2/*.npz 2>/dev/null) vue/*.npz 3d/*.npz decalage temps.txt \$(ls controle.json 2>/dev/null)" | tar xf - -C "$L"
[ -d "$E/points" ] || ssh_ "cd ~/s/eval && tar cf - points" | tar xf - -C "$E"
ssh_ "cat ~/s/eval/comparaison.txt" > "$E/comparaison.txt"
"$PY" -m labo.reel.evaluer resumer "$L" --poids "$poids" --lecture $lecture --surface "$surface" --secondes $(($(date +%s) - t0))
