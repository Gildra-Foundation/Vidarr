"""Run three independent processes. Measure a preflight and all 224 wearer views."""

from pathlib import Path
import csv
import json
import os
import subprocess as sp
import sys
import time

fixtures = Path("../../apps/web/tests/auction/completion/fixtures")
jobs = [
    f"{key}/{f['id']}"
    for key in sorted(json.loads(Path("captures.json").read_bytes()))
    for f in json.loads((fixtures / key / "manifest.json").read_bytes())["files"]
    if f.get("id")
]
if len(jobs) != 14:
    raise ValueError(jobs)

exe = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
with (out / "timing.csv").open("x") as stream:
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow("run wall_s user_s sys_s rss_kib ns_per_plan".split())
    for i in range(3):
        data = out / f"alloc-{i}.csv"
        report = out / f"meta-{i}.txt"
        with data.open("x") as raw, report.open("x") as meta:
            start = time.monotonic()
            with sp.Popen([exe, *jobs], stdout=raw, stderr=meta) as process:
                _, status, usage = os.wait4(process.pid, 0)
                process.returncode = os.waitstatus_to_exitcode(status)
            wall = time.monotonic() - start
        if process.returncode:
            raise RuntimeError(report.read_text())
        plan, *bounds = report.read_text().splitlines()
        if len(bounds) != 2 or not plan.startswith("ns_per_plan="):
            raise ValueError(report)
        if i == 0:
            (out / "bounds.txt").write_text("\n".join(bounds) + "\n")
        if (
            data.read_bytes() != (out / "alloc-0.csv").read_bytes()
            or "\n".join(bounds) + "\n" != (out / "bounds.txt").read_text()
        ):
            raise ValueError("allocation or dimensions changed between processes")
        writer.writerow(
            [
                i,
                f"{wall:.6f}",
                usage.ru_utime,
                usage.ru_stime,
                usage.ru_maxrss,
                int(plan.split("=")[1]),
            ]
        )
