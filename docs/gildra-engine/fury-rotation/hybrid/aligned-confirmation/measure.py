"""Fresh release processes, alternating order and worker grants."""

import csv
from hashlib import sha256
from pathlib import Path
import sys
from measure_hybrid_scaling import measure

binary = Path(sys.argv[1]).resolve()
expected = Path(__file__).with_name("rows.txt").read_bytes()
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow("trial mode workers wall_s user_s sys_s rss_kib digest".split())
for trial in range(3):
    for workers in ((1, 2) if trial != 1 else (2, 1)):
        modes = ["joint", "separate"]
        if (trial + workers) % 2:
            modes.reverse()
        for mode in modes:
            actual, usage = measure([binary, mode, str(workers)])
            if actual != expected:
                raise ValueError(f"{mode}/{workers}")
            out.writerow(
                [trial, mode, workers, *usage.values(), sha256(actual).hexdigest()]
            )
            sys.stdout.flush()
