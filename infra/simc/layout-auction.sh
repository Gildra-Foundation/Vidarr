#!/bin/sh
# Train on shipped example actors. Never ship instrumentation or the traces.
set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bolt=/usr/lib/llvm-19/bin/llvm-bolt
"$bolt" engine/simc --no-threads -instrument -instrumentation-file="$tmp/counts" -o "$tmp/probe"
for spec in Warrior_Fury Mage_Fire Rogue_Outlaw Hunter_Marksmanship Death_Knight_Frost; do
    "$tmp/probe" "profiles/MID2/MID2_$spec.simc" iterations=32 threads=1 max_time=120 \
        deterministic=1 report_details=0 fixed_time=1 vary_combat_length=0 > "$tmp/output" || { cat "$tmp/output"; exit 1; }
    test -s "$tmp/counts"
    mv "$tmp/counts" "$tmp/$spec.fdata"
done
merge-fdata-19 "$tmp"/*.fdata > "$tmp/all"
"$bolt" engine/simc --no-threads -data="$tmp/all" -reorder-blocks=ext-tsp \
    -reorder-functions=hfsort+ -split-functions -split-all-cold -o "$tmp/optimized"
mv "$tmp/optimized" engine/simc
