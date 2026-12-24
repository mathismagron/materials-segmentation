#!/bin/bash
# Sur le nœud de connexion (Internet), depuis le dossier extrait de banc.tar : Blender portable et environnements uv.
set -euo pipefail
cd "$(dirname "$0")/../.."
VERSION=5.2.6
SHA256=cb46b4a3f2cb033e4a1813d024ca5b184bd8738194e5aca8e6d313cd8a4cde4e
DEST="${BLENDER52_DIR:-$HOME}"
if [ ! -x "$DEST/blender-$VERSION-linux-x64/blender" ]; then
    wget -q "https://download.blender.org/release/Blender5.2/blender-$VERSION-linux-x64.tar.xz" -O "$DEST/b.tar.xz"
    echo "$SHA256  $DEST/b.tar.xz" | sha256sum -c -
    tar -xJf "$DEST/b.tar.xz" -C "$DEST"
    rm "$DEST/b.tar.xz"
    if command -v setrpaths.sh >/dev/null 2>&1; then
        setrpaths.sh --path "$DEST/blender-$VERSION-linux-x64" --add_path "$DEST/blender-$VERSION-linux-x64/lib"
    fi
fi
"$DEST/blender-$VERSION-linux-x64/blender" -b --factory-startup --version | head -1
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
module load python/3.13
(cd code && uv sync --python "$(command -v python3.13)")
(cd donnees_code && uv sync --python "$(command -v python3.13)")
mkdir -p journaux
if ! donnees_code/.venv/bin/hf auth whoami >/dev/null 2>&1; then
    echo "jeton Hugging Face (droit d'écriture sur Xelema/materials-segmentation), gardé dans ~/.cache/huggingface :"
    donnees_code/.venv/bin/hf auth login
fi
echo "prêt : nohup bash code/cluster/lancer.sh > lancer.log 2>&1 &"
