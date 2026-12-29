#!/usr/bin/env bash
# From standalone/retail-market. Optional destination for a fresh run.
set -euo pipefail
z=../../docs/gildra-engine/fury-rotation/hybrid/racial-haste-batch
sha256sum --quiet -c "$z/inputs.sha256"
python3 -B "$z/verify_matrix.py" "$z/runs" | diff -u "$z/summary.csv" -
python3 -B "$z/verify_matrix.py" "$z/runs" summary | diff -u "$z/summary.txt" -
python3 -B "$z/test_verify.py"
if [[ $# -eq 0 ]]; then exit 0; fi
out=$(realpath "$1")
export CARGO_TARGET_DIR="$out/target"
cargo build --offline --locked --release
MALLOC_ARENA_MAX=2 python3 -B "$z/record_matrix.py" "$out/target/release/retail-market" "$out/runs"
python3 -B "$z/verify_matrix.py" "$out/runs" | diff -u "$z/summary.csv" -
python3 -B "$z/verify_matrix.py" "$out/runs" summary
cmp <(gzip -dc "$out/runs/actors.json.gz") <(gzip -dc "$z/runs/actors.json.gz")
