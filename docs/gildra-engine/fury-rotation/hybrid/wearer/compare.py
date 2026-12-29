"""Measure the same audit using one or three verified reads per realm."""

import csv
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reservations"))
import measure


def run(exe, mode):
    args = [exe, mode, *measure.jobs()]
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        start = time.monotonic_ns()
        with subprocess.Popen(args, stdout=stdout, stderr=stderr) as p:
            _, status, usage = os.wait4(p.pid, 0)
            p.returncode = os.waitstatus_to_exitcode(status)
        elapsed = (time.monotonic_ns() - start) / 1e9
        stderr.seek(0)
        costs = stderr.read().decode()
        if p.returncode:
            raise RuntimeError(costs)
        stdout.seek(0)
        return stdout.read(), costs, elapsed, usage


def audit(rows):
    expected = ["BloodElf81", "Pandaren90", "Dwarf90"]
    previous = {}
    with (HERE.parent / "lot-audit/results/counts.csv").open() as f:
        for r in csv.DictReader(f):
            if r["snapshot"] == "all":
                continue
            previous[r["snapshot"], r["realm"]] = r
    actual = list(csv.DictReader(StringIO(rows.decode())))
    if len(actual) != 3 * len(previous) or len(previous) != 14:
        raise ValueError("matrix size")
    for start in range(0, len(actual), 3):
        triple = actual[start : start + 3]
        elf = triple[0]
        old = previous.pop((elf["capture"], elf["realm"]))
        if elf["accepted"] != old["eligible"]:
            raise ValueError("changed historical eligibility")
        if [r["wearer"] for r in triple] != expected or any(
            r["capture"] != old["snapshot"]
            or r["realm"] != old["realm"]
            or r["rows"] != old["rows"]
            for r in triple
        ):
            raise ValueError("input mismatch")


def main():
    out = Path(sys.argv[1])
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "probe"
        meter = Path(work) / "meter.rs"
        source = (measure.HERE / "probe.rs").read_text()
        meter.write_text(
            source[source.index("static LIVE:") : source.index("fn main()")]
        )
        os.environ["VIDARR_METER"] = str(meter)
        measure.HERE = HERE
        measure.compile_probe(exe)

        with (out / "time.csv").open("w") as f, (out / "memory.csv").open("w") as m:
            w = csv.writer(f, lineterminator="\n")
            w.writerow("repeat mode wall_s user_s sys_s peak_kib".split())
            m.write("repeat,mode,capture,load_peak,retained\n")
            baseline = None
            for i in range(3):
                modes = ["shared", "separate"]
                if i % 2:
                    modes.reverse()
                for mode in modes:
                    rows, memory, elapsed, usage = run(exe, mode)
                    audit(rows)
                    if baseline is None:
                        baseline = rows
                        (out / "counts.csv").write_bytes(rows)
                    if rows != baseline:
                        raise ValueError("different per-lot decision digest")
                    if len(memory.splitlines()) != 5:
                        raise ValueError("catalogs")
                    w.writerow(
                        [
                            i + 1,
                            mode,
                            elapsed,
                            usage.ru_utime,
                            usage.ru_stime,
                            usage.ru_maxrss,
                        ]
                    )
                    for record in memory.splitlines():
                        m.write(f"{i+1},{mode},{record}\n")
                    m.flush()
                    f.flush()


if __name__ == "__main__":
    main()
