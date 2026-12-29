"""Fresh Linux processes in alternating order. Require identical ranking bytes."""

import csv
from pathlib import Path
import sys
from measure_hybrid_scaling import measure

exe = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow("run method workers wall_s user_s sys_s max_rss_kib".split())
runs = ("separate", "shared")
for run in (1, 2, 3):
    for method in (runs if run % 2 else runs[::-1]):
        workers = 4
        scores, cost = measure([exe, method, str(workers)])
        if len(scores.splitlines()) != 109:
            raise ValueError("incomplete")
        if run == 1 and method == "separate":
            out.write_bytes(scores)
        elif scores != out.read_bytes():
            raise ValueError("mismatch")
        writer.writerow([run, method, workers, *cost.values()])
        sys.stdout.flush()
