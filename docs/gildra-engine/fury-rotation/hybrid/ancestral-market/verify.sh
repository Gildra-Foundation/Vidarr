#!/usr/bin/env bash
# Run from standalone/retail-market at the report revision.
set -euo pipefail
d=../../docs/gildra-engine/fury-rotation/hybrid
r=$d/ancestral-market
sha256sum --quiet -c "$r/inputs.sha256"
python3 -B "$r/check.py" | diff -u "$r/check.txt" -
if [[ $# -eq 0 ]]; then exit 0; fi
out=$(realpath "$1")
export CARGO_TARGET_DIR="$out/target" CARGO_PROFILE_TEST_DEBUG=0 CARGO_BUILD_JOBS=2
cargo test --release --locked --offline --lib -- --test-threads=1 --nocapture > "$out/all.log" 2>&1
cargo test --release --locked --offline --lib -- --ignored --nocapture > "$out/ignored.log" 2>&1
cargo test --locked --offline --manifest-path ../retail-formulas/Cargo.toml --lib fury::profile:: -- --test-threads=2 > "$out/profile.log" 2>&1
cargo test --release --locked --offline --test independent -- --test-threads=1 > "$out/cli.log" 2>&1
for kind in all ignored profile cli; do
    echo "$kind"
    grep -E '^test result:' "$out/$kind.log" | sed 's/; [0-9]* filtered out; finished in [0-9.]*s$//'
done > "$out/tests.txt"
grep -hE '^test .* \.\.\. ok$' "$out"/{profile,cli}.log | LC_ALL=C sort >> "$out/tests.txt"
{ head -1 "$d/racial-haste-market/views.csv"; grep -o 'support,.*' "$out/all.log" | cut -d, -f2-; } > "$out/views.csv"
{ echo 'snapshot,item,low,high,side,wrong_slot'; grep -o 'faction_mask,.*' "$out/all.log" | cut -d, -f2-; } > "$out/masks.csv"
{ echo 'snapshot,realm,wearer,rows,sha256'; grep -o 'decisions,.*' "$out/all.log" | cut -d, -f2-; } > "$out/decisions.csv"
for name in tests.txt views.csv masks.csv decisions.csv; do cmp "$r/$name" "$out/$name"; done
python3 -B "$r/mutate.py" > "$out/mutations.csv"
cmp "$r/mutations.csv" "$out/mutations.csv"
cargo build --release --locked --offline --lib
python3 -B "$r/measure.py" "$out/target/release" "$out/meters"
for name in allocations.csv previous-allocations.csv limits.txt previous-limits.txt; do
    cmp "$r/$name" "$out/meters/$name"
done
cp "$out/meters/"* "$out"
python3 -B "$r/check.py" "$out"
