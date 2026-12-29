#!/usr/bin/env bash
# Run from standalone/retail-market at the report revision.
set -euo pipefail
d=../../docs/gildra-engine/fury-rotation/hybrid
r=$d/ancestral-market-order
sha256sum --quiet -c "$r/inputs.sha256"
python3 -B "$r/check.py" | diff -u "$r/check.txt" -
python3 -B "$r/test_check.py"
if [[ $# -eq 0 ]]; then exit 0; fi
out=$(realpath "$1")
export CARGO_TARGET_DIR="$out/target" CARGO_BUILD_JOBS=2
cargo test --release --locked --offline --test ancestral_cutoffs -- --ignored --show-output --test-threads=1 > "$out/ignored.log" 2>&1
{ head -1 "$r/markets.csv"; grep '^ordered,' "$out/ignored.log" | cut -d, -f2-; } > "$out/markets.csv"
{ head -1 "$r/pairs.csv"; grep '^pair,' "$out/ignored.log" | cut -d, -f2-; } > "$out/pairs.csv"
cmp "$r/markets.csv" "$out/markets.csv"
cmp "$r/pairs.csv" "$out/pairs.csv"
python3 -B "$r/check.py" "$out"
