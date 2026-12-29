#!/usr/bin/env bash
# Run in a disposable copy of standalone/retail-formulas. The output must
# be an empty directory outside this tree. Only Rust scoring is timed.
set -euo pipefail
report=$(dirname "$(realpath "$0")")
out=$(realpath "$1")
mkdir "$out"
python3 -B "$report/fixture.py" "$out/fixture"
cargo build --offline --locked --lib --release --target-dir "$out/build"
rustc --edition 2021 -O --extern retail_formulas="$out/build/release/libretail_formulas.rlib" \
    "$out/fixture/bench.rs" -o "$out/reuse"
"$out/reuse" 1 maghar_orc controls > "$out/controls.tsv"

# A second binary solves the Enrage distribution from scratch in every window.
mkdir "$out/uncached"
cp -r ../fury-poc "$out/uncached/"
cp -r . "$out/uncached/retail-formulas"
(
    cd "$out/uncached/retail-formulas"
    sed -i 's/if cycle == prior/if cycle == prior \&\& false/' fury/static_priority/enrage.rs
    grep -q 'if cycle == prior && false' fury/static_priority/enrage.rs
    cargo build --offline --locked --lib --release --target-dir "$out/uncached/build"
    rustc --edition 2021 -O --extern retail_formulas="$out/uncached/build/release/libretail_formulas.rlib" \
        "$out/fixture/bench.rs" -o "$out/fresh"
)
python3 -B "$out/fixture/measure.py" "$out" > "$out/summary.txt"
python3 -B "$out/fixture/order.py" "$out" > "$out/order.txt"
python3 -B "$report/audit.py" "$out" > "$out/audit.txt"
