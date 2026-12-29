#!/usr/bin/env bash
# From standalone/retail-market with the reference captures present.
set -euo pipefail
d=../../docs/gildra-engine/fury-rotation/hybrid
old=$d/racial-haste-batch
new=$d/racial-batch-recheck
sha256sum --quiet -c "$new/inputs.sha256"
python3 -B "$old/verify_matrix.py" "$new/runs" | diff -u "$new/summary.csv" -
python3 -B "$old/verify_matrix.py" "$new/runs" summary | diff -u "$new/summary.txt" -
cmp "$new/summary.csv" "$old/summary.csv"
python3 -B - "$old" "$new" <<'PY'
from pathlib import Path
import gzip
import json
import sys
a,b=[json.loads(gzip.decompress((Path(path)/"runs/actors.json.gz").read_bytes())) for path in sys.argv[1:]]
diff=[(i,sorted(k for k in set(x)|set(y) if x.get(k)!=y.get(k))) for i,(x,y) in enumerate(zip(a,b,strict=True)) if x!=y]
if diff!=[(34,["checked","refined"])] or b[34]["actor"]["race"]!="orc":
    raise ValueError(diff)
print("Changed forecasts",diff)
PY
if [[ $# -eq 0 ]]; then exit 0; fi
out=$(realpath "$1")
cargo build --offline --locked --release --target-dir "$out/target"
MALLOC_ARENA_MAX=2 python3 -B "$old/record_matrix.py" "$out/target/release/retail-market" "$out/runs"
python3 -B "$old/verify_matrix.py" "$out/runs" | diff -u "$new/summary.csv" -
cmp <(gzip -dc "$out/runs/actors.json.gz") <(gzip -dc "$new/runs/actors.json.gz")
python3 -B "$old/verify_matrix.py" "$out/runs" summary
