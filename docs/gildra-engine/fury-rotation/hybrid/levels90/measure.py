"""Measure the complete 81/90 DBC audit in fresh single-threaded processes."""

import csv
from pathlib import Path
import sys

sys.path.insert(0, str(Path("../retail-formulas").resolve()))
from measure_hybrid_scaling import measure

exe = Path(sys.argv[1]).resolve()
case = "levels::tests::all_dbc_levels_before_slot_restrictions"
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow("run wall_s user_s sys_s max_rss_kib".split())
first = None
for i in range(3):
    output, cost = measure(
        [str(exe), case, "--exact", "--nocapture", "--test-threads=1"]
    )
    if b"test result: ok. 1 passed" not in output:
        raise ValueError("missing DBC test")
    rows = output.split(b"test result:")[0]
    if b"DBC 81/90 comparisons 31781" not in rows or (i and rows != first):
        raise ValueError("unstable DBC result")
    first = rows
    writer.writerow([i + 1, *cost.values()])
