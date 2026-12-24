#!/bin/bash
# Rend les scènes préparées du second verdict sur une machine Ubuntu 24.04 à GPU NVIDIA (Blender 4.2.8, OptiX).
# Réservé à l'agent qui a ouvert le lot : le paquet contient la vérité. Les messages ne donnent que des états.
# Sur le PC, depuis n'importe où :
#   bash verdict2/rendre_vm.sh lancer <ip>      fait le paquet, l'envoie, lance le rendu détaché (relance : reprise)
#   bash verdict2/rendre_vm.sh etat <ip>        poses finies, échecs, appareil
#   bash verdict2/rendre_vm.sh rapatrier <ip>   ramène les bruts, vérifie chaque fichier, puis efface la machine
#   bash verdict2/rendre_vm.sh effacer <ip>     efface sans rapatrier
# Variables : PARALLELE (scènes rendues en même temps, 2), POSES, UTILISATEUR (ubuntu), CLE, CONNUS (fichier d'hôtes
# connus), DOSSIER (sur la machine, seul dossier écrit et effacé), BLENDER (sur la machine, téléchargé s'il manque).
# Le nombre d'échantillons et le mode de rendu sont dans scene.json. Une demi-pose finie (fichier `fait`) est sautée.
set -o pipefail
POSES=${POSES:-0 8 10 13 24 73 77 83}
PARALLELE=${PARALLELE:-2}
V=${DOSSIER:-/travail/verdict2}

# --- Sur la machine louée, dans $V ---
ARCHIVE=blender-4.2.8-linux-x64
SHA=238812c5be9ac53e69c833eaf8b6d78990a6d6b1e50a5300db20782581015167
export BLENDER=${BLENDER:-/travail/$ARCHIVE/blender}

installer() {
  if "$BLENDER" -b --factory-startup --version | head -1 && ldconfig -p | grep -q libnvoptix.so.1; then return 0; fi
  local apt="sudo DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get -qq -o DPkg::Lock::Timeout=600"
  $apt update && $apt install -y --no-install-recommends wget xz-utils libxrender1 libxi6 libxkbcommon0 libsm6 \
    libxxf86vm1 libxfixes3 libgl1 libegl1 libglib2.0-0 libx11-6 libxext6 || return 1
  if ! ldconfig -p | grep -q libnvoptix.so.1; then
    # OptiX est dans libnvidia-gl : exactement la version du pilote en place, pour ne pas le désaccorder.
    read -r p v < <(dpkg-query -W -f='${Package} ${Version}\n' 'libnvidia-compute-*' | awk 'NF == 2' | head -1)
    [ -n "$v" ] && $apt install -y --no-install-recommends --no-upgrade "${p/compute/gl}=$v" || {
      echo "OptiX absent et pas installable sans toucher au pilote"; return 1; }
  fi
  BLENDER=$V/$ARCHIVE/blender
  if [ ! -x "$BLENDER" ]; then
    wget -q "https://download.blender.org/release/Blender4.2/$ARCHIVE.tar.xz" -O "$V/b.tar.xz" &&
      echo "$SHA  $V/b.tar.xz" | sha256sum -c --quiet - && tar -xJf "$V/b.tar.xz" -C "$V" && rm "$V/b.tar.xz" || return 1
  fi
  "$BLENDER" -b --factory-startup --version | head -1
}

rendre_scene() {  # deux essais : le second reprend où le premier s'est arrêté
  for _ in 1 2; do
    # shellcheck disable=SC2086
    "$BLENDER" -b --factory-startup --python-exit-code 1 -P "$V/rendre.py" -- "$1" ${APPAREIL---gpu} \
      --poses $POSES ${ECHANTILLONS:+--echantillons $ECHANTILLONS} >> "$1/journal.txt" 2>&1 && return 0
  done
  echo "$(basename "$1") : échec"
  return 1
}

travailler() {
  exec 9> "$V/verrou"
  flock -n 9 || { echo "rendu déjà en cours"; return 0; }
  rm -f "$V/fini"
  export TMPDIR=$V/tmp
  mkdir -p "$TMPDIR"
  local debut=$SECONDS code=0
  installer || { echo "installation manquée" | tee "$V/fini"; return 1; }
  echo "installé en $((SECONDS - debut)) s"
  printf '%s\n' "$V"/w0?/ | xargs -P "$PARALLELE" -I{} bash "$V/rendre_vm.sh" _scene {} || code=1
  (cd "$V" && find w0?/brut -type f -print0 | sort -z | xargs -0 sha256sum > sommes.txt)
  echo "fini en $((SECONDS - debut)) s, code $code" | tee "$V/fini"
}

compter() {
  echo "demi-poses finies : $(find "$V" -name fait | wc -l) sur $((2 * $(wc -w <<< "$POSES") * $(find "$V" -maxdepth 1 -name 'w0?' | wc -l)))"
  grep -ho '^GPU [A-Z]*' "$V"/w0?/journal.txt | sort | uniq -c
  tail -n 4 "$V/journal.txt"
  nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader
}

case $1 in
  _travailler) travailler; exit ;;
  _scene) rendre_scene "${2%/}"; exit ;;
  _compter) compter; exit ;;
esac

# --- Sur le PC ---
[ -n "$2" ] || [ "$1" = paquet ] || { sed -n '4,9p' "$0"; exit 1; }
cd "$(dirname "$0")/.." || exit 1
DONNEES=$(cygpath -u "${MATERIALS_SEG_DATA:-D:/materials-seg-data}")/verdict2-affinite
ICI=$DONNEES/vm
distant() { ssh -i "${CLE:-$HOME/.ssh/ovh_gpu}" -o UserKnownHostsFile="${CONNUS:-$HOME/.ssh/known_hosts}" \
  -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o LogLevel=ERROR \
  "${UTILISATEUR:-ubuntu}@$IP" "$@"; }
IP=$2

paquet() {
  mkdir -p "$ICI" && rm -rf "$ICI/v2" && mkdir "$ICI/v2" || return 1
  for f in ../banc-synthese/blender/rendre.py verdict2/rendre_vm.sh; do  # git met des fins de ligne Windows
    sed 's/\r$//' "$f" > "$ICI/v2/$(basename "$f")"
  done
  for d in "$DONNEES"/w0?; do
    mkdir "$ICI/v2/$(basename "$d")"
    cp -r "$d"/verite/{scene.json,geometrie.npz} "$ICI/v2/$(basename "$d")/" || return 1
    [ ! -d "$d/verite/textures" ] || cp -r "$d/verite/textures" "$ICI/v2/$(basename "$d")/"
  done
  tar -C "$ICI/v2" -czf "$ICI/paquet.tgz" . && rm -rf "$ICI/v2"
  echo "paquet : $(find "$DONNEES"/w0? -maxdepth 0 | wc -l) scènes, $(du -m "$ICI/paquet.tgz" | cut -f1) Mo"
}

effacer() {
  [[ $V == */verdict2 ]] || { echo "dossier inattendu, rien effacé"; return 1; }
  distant "pkill -f '[/]${V#/}/'; sleep 2; rm -rf '$V'; [ ! -e '$V' ] && echo 'machine effacée'"
}

rapatrier() {
  distant "cat $V/fini" | grep "code 0" || { echo "rendu pas fini ou manqué, rien rapatrié"; return 1; }
  rm -rf "$ICI/recu" && mkdir -p "$ICI/recu" || return 1
  distant "cd $V && tar -cf - sommes.txt w0?/brut w0?/journal.txt" | tar -C "$ICI/recu" -xf - || return 1
  (cd "$ICI/recu" && sha256sum -c --quiet sommes.txt) || { echo "fichiers abîmés, machine gardée"; return 1; }
  for d in "$ICI"/recu/w0?; do
    verite=$DONNEES/$(basename "$d")/verite
    for k in $POSES; do
      [ -f "$d/brut/$(printf 'pose_%02d' "$k")/b/fait" ] || { echo "poses manquantes, machine gardée"; return 1; }
    done
    [ ! -d "$verite/brut" ] || mv "$verite/brut" "$verite/brut_avant_$(date +%s)"  # rendus partiels du PC
    mv "$d/brut" "$verite/brut" && mv "$d/journal.txt" "$verite/journal_rendu.txt" || return 1
  done
  echo "$(wc -l < "$ICI/recu/sommes.txt") fichiers rapatriés et conformes"
  rm -rf "$ICI" && effacer
}

case $1 in
  paquet) paquet ;;
  lancer)
    paquet && distant "umask 077; mkdir -p $V && tar -C $V -xzf -" < "$ICI/paquet.tgz" && rm "$ICI/paquet.tgz" &&
      distant "PARALLELE=$PARALLELE POSES='$POSES' DOSSIER=$V setsid nohup bash $V/rendre_vm.sh _travailler \
        >> $V/journal.txt 2>&1 < /dev/null & sleep 1; echo lancé" ;;
  etat) distant "POSES='$POSES' DOSSIER=$V bash $V/rendre_vm.sh _compter" ;;
  rapatrier) rapatrier ;;
  effacer) effacer ;;
  *) sed -n '4,9p' "$0"; exit 1 ;;
esac
