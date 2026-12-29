"""Measure the isolated six-profile calculation and require identical results."""

import csv
from pathlib import Path
import sys

from measure_hybrid_scaling import measure


binary = Path(sys.argv[1]).resolve()
expected = Path(__file__).with_name("scores.tsv").read_bytes()
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(("workers", "wall_s", "user_s", "sys_s", "max_rss_kib"))
for workers in (1, 2, 2, 1, 1, 2):
    observed, usage = measure([binary, str(workers)])
    if observed != expected:
        raise ValueError(f"{workers} workers changed the results")
    writer.writerow((workers, *usage.values()))
