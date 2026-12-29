"""Time one fresh Linux process per row. Run from standalone/retail-formulas."""

import csv
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow("repeat limit_mib live_mib workers wall_ms cpu_ms rss_kib".split())
with tempfile.TemporaryDirectory() as work:
    exe = Path(work) / "probe"
    source = Path(__file__).with_name("probe.rs")
    subprocess.run(["rustc", "--edition=2021", "-O", source, "-o", exe], check=True)
    for i in range(5):
        cases = [0, 24] if i % 2 == 0 else [24, 0]
        for cap in cases:
            start = time.monotonic_ns()
            with subprocess.Popen(
                [exe, str(cap)], stdout=subprocess.PIPE, text=True
            ) as proc:
                _, status, u = os.wait4(proc.pid, 0)
                wall = (time.monotonic_ns() - start) / 1e6
                proc.returncode = os.waitstatus_to_exitcode(status)
                if proc.returncode:
                    raise RuntimeError(proc.returncode)
                live, shares = proc.stdout.read().split()
            if int(live) != (cap or 40) or shares != "+".join(
                ["2" if cap else "1"] * 8
            ):
                raise ValueError(f"{live} MiB in {shares} on limit {cap}")
            out.writerow(
                [
                    i + 1,
                    cap,
                    live,
                    shares,
                    f"{wall:.3f}",
                    f"{(u.ru_utime+u.ru_stime)*1000:.3f}",
                    u.ru_maxrss,
                ]
            )
