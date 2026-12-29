#!/usr/bin/env bash
# Replay only the structural change on its 20-race reference.
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
out=$(realpath "$1")
mkdir "$out/source"
code=../../docs/gildra-engine/fury-rotation/hybrid/nightborne-market/wearers
git -C "$repo" archive 42ba0718 standalone/retail-market standalone/retail-formulas | tar xf - -C "$out/source"
for item in standalone/fury-poc apps packages docs; do
    ln -s "$repo/$item" "$out/source/$item"
done
patch -p1 -d "$out/source" < "$code/roster.patch"
cd "$out/source/standalone/retail-market"
bash "$code/replay.sh" 40 "$code" "${@:2}"
