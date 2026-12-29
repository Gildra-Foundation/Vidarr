#!/usr/bin/env bash
# Run from standalone/retail-market. Without arguments, audit saved results.
set -euo pipefail
d=../../docs/gildra-engine/fury-rotation/hybrid
r=$d/racial-haste-market
sha256sum --quiet -c "$r/inputs.sha256"
python3 -B "$r/check.py" | diff -u "$r/check.txt" -
if [[ $# -eq 0 ]]; then exit 0; fi
out=$(realpath "$1")
export CARGO_TARGET_DIR="$out/target" CARGO_PROFILE_TEST_DEBUG=0
cargo test --release --locked --offline --lib -- --test-threads=1 --nocapture > "$out/all.log" 2>&1
cargo test --release --locked --offline --lib -- --ignored --nocapture > "$out/ignored.log" 2>&1
for kind in all ignored; do
    echo "$kind"
    grep -E '^test result:' "$out/$kind.log" | sed 's/; [0-9]* filtered out; finished in [0-9.]*s$//'
done > "$out/tests.txt"
cmp "$r/tests.txt" "$out/tests.txt"
{ head -1 "$r/views.csv"; grep -o 'support,.*' "$out/all.log" | cut -d, -f2-; } > "$out/views.csv"
cmp "$r/views.csv" "$out/views.csv"
python3 -B "$r/mutations.py" > "$out/mutations.csv"
cmp "$r/mutations.csv" "$out/mutations.csv"
cargo build --release --locked --offline --lib
python3 -B "$r/measure.py" "$out/target/release" "$out/meters"
for name in allocations.csv previous-allocations.csv limits.txt previous-limits.txt; do
    cmp "$r/$name" "$out/meters/$name"
done
cp "$out/meters/"* "$out"
python3 -B "$r/check.py" "$out"
