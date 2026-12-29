"""Measure the isolated debug profile import test in fresh processes."""

import csv
from pathlib import Path
import resource
import subprocess
import sys
import time

writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(("run", "wall_s", "cpu_s", "peak_so_far_kib"))
for step in range(3):
    previous = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.perf_counter()
    p = subprocess.run(
        [
            str(Path(sys.argv[1]).resolve()),
            "equipment::owned_price::",
            "--test-threads=1",
        ],
        capture_output=True,
        check=True,
    )
    wall = time.perf_counter() - start
    if b"1 passed; 0 failed" not in p.stdout:
        raise ValueError(p.stdout)
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = after.ru_utime + after.ru_stime - previous.ru_utime - previous.ru_stime
    writer.writerow((step, f"{wall:.6f}", f"{cpu:.6f}", after.ru_maxrss))
