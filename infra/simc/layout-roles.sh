#!/bin/sh
# Train only on upstream examples. Keep instrumentation out of the shipped ELF.
set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
/usr/lib/llvm-19/bin/llvm-bolt engine/simc --no-threads -instrument -instrumentation-file="$tmp/counts" -o "$tmp/probe"
for spec in Death_Knight_Blood Monk_Brewmaster Death_Knight_Blood_Deathbringer; do
    "$tmp/probe" "profiles/MID2/MID2_$spec.simc" iterations=12 threads=1 max_time=120 seed=31459 \
        enemy=Training actions=auto_attack,damage=275000,attack_speed=2/spell_nuke,damage=375000,cooldown=4 \
        > "$tmp/output" || { cat "$tmp/output"; exit 1; }
    test -s "$tmp/counts"
    mv "$tmp/counts" "$tmp/$spec.fdata"
done
merge-fdata-19 "$tmp"/*.fdata > "$tmp/all"
/usr/lib/llvm-19/bin/llvm-bolt engine/simc --no-threads -data="$tmp/all" -reorder-blocks=ext-tsp \
    -reorder-functions=hfsort+ -split-functions -split-all-cold -o "$tmp/optimized"
mv "$tmp/optimized" engine/simc
