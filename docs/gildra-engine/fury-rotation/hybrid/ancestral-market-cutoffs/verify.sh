#!/usr/bin/env bash
# Run from standalone/retail-market at the report revision.
set -euo pipefail
d=../../docs/gildra-engine/fury-rotation/hybrid
r=$d/ancestral-market-cutoffs
sha256sum --quiet -c "$r/inputs.sha256"
python3 -B "$r/check.py" | diff -u "$r/check.txt" -
if [[ $# -eq 0 ]]; then exit 0; fi
out=$(realpath "$1")
export CARGO_TARGET_DIR="$out/target" CARGO_BUILD_JOBS=2
cargo test --release --locked --offline --test ancestral_cutoffs -- --ignored --nocapture > "$out/cutoffs.log" 2>&1
{ head -1 "$r/cutoffs.csv"; grep -o 'cutoff,.*' "$out/cutoffs.log" | cut -d, -f2-; } > "$out/cutoffs.csv"
cmp "$r/cutoffs.csv" "$out/cutoffs.csv"
cargo build --release --locked --offline --lib
python3 -B "$r/reference.py" "$out/target/release" | cmp "$r/cutoffs.csv" -
python3 -B "$r/reference.py" "$out/target/release" --mutate | cmp "$r/mutations.csv" -
