#!/bin/bash
# Rend le lot dev2 sur une machine Linux louée (Ubuntu ou Debian, carte NVIDIA, pilote déjà installé), avec OptiX.
# À lancer dans le dossier extrait de `envoi.tar` : bash rendre_vm.sh [scenes...]
# Relancer la même commande après un arrêt : une pose finie est sautée. Chaque scène finie donne `retour/<scene>.tar`.
# Plus vite et un peu plus bruité : ECHANTILLONS=1024 bash rendre_vm.sh (2048 par LED au plus sinon).
set -euo pipefail
cd "$(dirname "$0")"
VERSION=5.2.6
SHA256=cb46b4a3f2cb033e4a1813d024ca5b184bd8738194e5aca8e6d313cd8a4cde4e
POSES="0 8 10 13 24 73 77 83"
ARCHIVE=blender-$VERSION-linux-x64
[ "$(id -u)" = 0 ] && SUDO= || SUDO=sudo
if [ ! -x "$ARCHIVE/blender" ]; then
    $SUDO apt-get update -qq
    $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq wget xz-utils libxrender1 libxi6 libxkbcommon0 \
        libsm6 libxxf86vm1 libxfixes3 libgl1 libegl1 libglib2.0-0 libx11-6 libxext6 \
        libwayland-client0 libwayland-cursor0 libwayland-egl1 >/dev/null
    wget -q "https://download.blender.org/release/Blender5.2/$ARCHIVE.tar.xz" -O blender.tar.xz
    echo "$SHA256  blender.tar.xz" | sha256sum -c -
    rm -rf extrait && mkdir extrait && tar -xJf blender.tar.xz -C extrait
    mv "extrait/$ARCHIVE" . && rm -r extrait blender.tar.xz
fi
"$ARCHIVE/blender" -b --factory-startup --version | sed -n 1p
nvidia-smi --query-gpu=name,driver_version --format=csv,noheader
ldconfig -p | grep -q libnvoptix || echo "attention : libnvoptix absente du pilote, Cycles passera par CUDA, plus lent"
mkdir -p retour journaux
toutes=$(ls -d d[01]*/ | tr -d /)
[ $# -gt 0 ] || set -- $(grep -v _d4 <<< "$toutes") $(grep _d4 <<< "$toutes")  # les scènes en d8 d'abord
echecs=
for scene in "$@"; do
    if [ -f "retour/$scene.tar" ]; then echo "$scene : déjà rendue"; continue; fi
    debut=$(date +%s) en_plus=
    if [ -n "${ECHANTILLONS:-}" ] && grep -q '"par_led": true' "$scene/verite/scene.json"; then
        en_plus="--echantillons $ECHANTILLONS"
    fi
    if "$ARCHIVE/blender" -b --factory-startup --python-exit-code 1 -P rendre_dev2.py -- "$scene/verite" --gpu \
        --poses $POSES $en_plus > "journaux/$scene.log" 2>&1; then
        tar -cf "retour/$scene.partiel" "$scene/verite/brut" && mv "retour/$scene.partiel" "retour/$scene.tar"
        echo "$scene : $(grep -m1 '^GPU' "journaux/$scene.log"), $(( $(date +%s) - debut )) s, $(du -h "retour/$scene.tar" | cut -f1)"
    else
        echo "$scene : échec, voir journaux/$scene.log"; tail -3 "journaux/$scene.log"; echecs="$echecs $scene"
    fi
done
[ -z "$echecs" ] && echo "tout est rendu" || { echo "à relancer :$echecs"; exit 1; }
