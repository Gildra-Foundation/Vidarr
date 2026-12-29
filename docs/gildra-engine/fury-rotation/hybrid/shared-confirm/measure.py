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
        workers = 2
        scores, cost = measure([exe, method, str(workers)])
        if len(scores.splitlines()) != 127:
            raise ValueError("incomplete")
        if run == 1 and method == "separate":
            out.write_bytes(
                b"".join(
                    row
                    for row in scores.splitlines(keepends=True)
                    if not row.startswith(b"pilot\t")
                )
            )
            out.with_name("pilot.tsv").write_bytes(
                b"stage\tactor\tmarket\tseed\tgroups\tranking\n"
                + b"".join(
                    row
                    for row in scores.splitlines(keepends=True)
                    if row.startswith(b"pilot\t")
                )
            )
            pilot = scores
        elif scores != pilot:
            raise ValueError("mismatch")
        writer.writerow([run, method, workers, *cost.values()])
        sys.stdout.flush()
