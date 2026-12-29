"""Cold isolated processes. Compare both routes and both worker budgets byte for byte."""

import csv
from pathlib import Path
import sys

from measure_hybrid_scaling import measure

binary = Path(sys.argv[1]).resolve()
expected = Path(__file__).with_name("scores.tsv").read_bytes()
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(
    ("trial", "route", "workers", "wall_s", "user_s", "sys_s", "max_rss_kib")
)
for trial in range(3):
    for workers in ((1, 2) if trial != 1 else (2, 1)):
        routes = ("direct", "independent")
        if (trial + workers) % 2:
            routes = routes[::-1]
        for mode in routes:
            observed, usage = measure([binary, mode, str(workers)])
            if observed != expected:
                raise ValueError(f"{mode}/{workers} changed the results")
            writer.writerow((trial, mode, workers, *usage.values()))
            sys.stdout.flush()
