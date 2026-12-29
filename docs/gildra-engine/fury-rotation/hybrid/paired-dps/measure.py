"""One Linux process per measurement, alternate order and retain raw errors."""

from pathlib import Path
import math
import csv
import sys
import json
from statistics import median


def run(exe):
    from measure_hybrid_scaling import measure

    for n in (4096, 262144):
        for i in range(5):
            for mode in ("retain", "reduce")[:: (-1) ** i]:
                raw, t = measure([str(exe), mode, str(n)])
                samples, peak = raw.decode().strip().rsplit("\n", 1)
                t["vmhwm_kib"] = int(peak)
                print(json.dumps(dict(n=n, trial=i, mode=mode, data=samples, time=t)))


def verify(src):
    rows = [json.loads(line) for line in src.read_text().splitlines()]
    assert len(rows) == 20
    for n in (4096, 262144):
        data = {}
        for mode in ("retain", "reduce"):
            sub = [row for row in rows if row["mode"] == mode and row["n"] == n]
            assert [row["trial"] for row in sub] == list(range(5))
            assert len({row["data"] for row in sub}) == 1
            data[mode] = {
                (int(a), int(b)): float(v)
                for a, b, v in csv.reader(sub[0]["data"].splitlines())
            }
            assert data[mode].keys() == {
                (i, j) for i in range(6) for j in range(i + 1, 6)
            }
            times = [r["time"] for r in sub]
            wall = [float(t["wall_s"]) * 1000 for t in times]
            cpu = [(float(t["user_s"]) + float(t["sys_s"])) * 1000 for t in times]
            rss = max(int(t["vmhwm_kib"]) for t in times)
            print(
                n,
                mode,
                f"wall_ms {median(wall):.3f} [{min(wall):.3f},{max(wall):.3f}] cpu_ms {median(cpu):.3f} peak_KiB {rss}",
            )
        err = max(abs(v - data["reduce"][k]) for k, v in data["retain"].items())
        assert math.isfinite(err) and err < 1e-7
        print("max_abs_dps_se", err)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(Path(sys.argv[1]).resolve())
    else:
        verify(Path(__file__).with_name("runs.jsonl"))
