#!/usr/bin/env bash
# Score the previous Orc/Troll fixture and verify every line by its old digest.
set -euo pipefail
prior=$(dirname "$(realpath "$0")")/../racial-priority
out=$(realpath "$1")
rustc --edition 2021 -O --extern retail_formulas="$out/build/release/libretail_formulas.rlib" \
    "$prior/bench.rs" -o "$out/legacy"
for race in orc troll; do
    for model in static enrage; do
        digest=$("$out/legacy" 1 "$race" "$model" | sha256sum | cut -d' ' -f1)
        expected=$(awk -F, -v r="$race" -v m="$model" '$2=="reuse" && $3==r && $4==m {print $10}' "$prior/times.csv" | sort -u)
        test "$digest" = "$expected"
        echo "$race $model $digest"
    done
done
