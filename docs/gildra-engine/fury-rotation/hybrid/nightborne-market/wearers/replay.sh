#!/usr/bin/env bash
# Run from standalone/retail-market at the revision of the admission step.
set -euo pipefail
code=../../docs/gildra-engine/fury-rotation/hybrid/nightborne-market/wearers
width=$1
report=$2
if [[ "$report" != "--record" ]]; then
    sha256sum --quiet -c "$report/inputs.sha256"
    python3 -B "$code/verify.py" "$width" "$report" | diff -u "$report/check.txt" -
    if [[ $# == 2 ]]; then exit 0; fi
fi
out=$(realpath "$3")
export CARGO_TARGET_DIR="$out/target" CARGO_PROFILE_TEST_DEBUG=0 CARGO_BUILD_JOBS=2
cargo test --release --locked --offline --lib -- --test-threads=1 --nocapture > "$out/lib.log" 2>&1
exe=$(sed -n 's/^ *Running unittests src\/lib.rs (\(.*\))$/\1/p' "$out/lib.log")
python3 -B "$code/measure.py" "$exe" "$out"
if ((width>40)); then
    cargo test --release --locked --offline --test independent -- --test-threads=1 > "$out/cli.log" 2>&1
fi
python3 -B "$code/mutate.py" "$width" > "$out/mutations.csv"
python3 -B "$code/verify.py" "$width" "$out" "$out" | tee "$out/check.txt"
if [[ "$report" == "--record" ]]; then exit 0; fi
for name in tests.txt mutations.csv views.csv decisions.csv; do
    cmp "$out/$name" "$report/$name"
done
