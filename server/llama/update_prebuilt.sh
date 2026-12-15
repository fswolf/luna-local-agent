#!/usr/bin/env bash
# Download the newest prebuilt llama.cpp (Linux, Vulkan) next to the ones
# you have, and point bin at it. The old build stays in prebuilt/, so going
# back is: ln -sfn prebuilt/<old folder> bin
#
#   ./update_prebuilt.sh
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"

command -v unzip >/dev/null || { echo "Needs unzip: sudo apt install unzip" >&2; exit 1; }

URL=$(curl -s https://api.github.com/repos/ggml-org/llama.cpp/releases/latest \
      | grep -o 'https://[^"]*ubuntu-vulkan-x64[^"]*' | head -1)
[ -n "$URL" ] || { echo "Couldn't find a Linux Vulkan build in the latest release." >&2; exit 1; }
TAG=$(basename "$URL" | grep -o 'b[0-9]\+' | head -1)
DEST="prebuilt/llama-$TAG"
[ -e "$DEST" ] && { echo "Already have $DEST - nothing to do."; exit 0; }

echo "Downloading $TAG ..."
mkdir -p "$DEST"
curl -L --fail -o "$DEST/pkg" "$URL"
case "$URL" in
    *.zip) unzip -q "$DEST/pkg" -d "$DEST" ;;
    *) tar xf "$DEST/pkg" -C "$DEST" ;;
esac
rm "$DEST/pkg"

SERVER=$(find "$DEST" -name llama-server -type f | head -1)
[ -n "$SERVER" ] || { echo "No llama-server in the download (see $DEST)." >&2; exit 1; }
chmod +x "$(dirname "$SERVER")"/llama-* 2>/dev/null || true

OLD=$(readlink bin || true)
ln -sfn "$(dirname "$SERVER")" bin
echo "bin now -> $(readlink bin) (was $OLD)"
./bin/llama-server --version
