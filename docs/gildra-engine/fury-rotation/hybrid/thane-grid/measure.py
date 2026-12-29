"""One serial and one parallel process. Reject changed results."""

import csv
from pathlib import Path
import sys
from measure_hybrid_scaling import measure

exe = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow("workers wall_s user_s sys_s peak_kib".split())
for workers in [8, 1]:
    result, cost = measure([str(exe), str(workers)])
    if len(result.splitlines()) != 17:
        raise ValueError("matrix")
    if workers == 8:
        out.write_bytes(result)
    elif out.read_bytes() != result:
        raise ValueError("worker count changed results")
    writer.writerow([workers, *cost.values()])
    sys.stdout.flush()
