"""Repeat one process per timing and check each job against its batch."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "market-retry"))
import clock_runs as original
from replay import cases, r


def record(exe, root):
    root.mkdir()
    with (root / "clock.jsonl").open("x") as out:
        for name, case, _ in cases():
            i = case.CONTROLS[0]
            with tempfile.TemporaryDirectory() as work:
                source = Path(work) / name
                r.record(
                    exe,
                    source,
                    profiles=case.PROFILES,
                    seeds=case.SEEDS,
                    series=lambda: original.schedule(i),
                    memory_mib=160,
                )
                with (source / "time.csv").open() as f:
                    times = list(csv.DictReader(f))
                resources = (source / "resources.jsonl").read_text().splitlines()
                for n, (t, line) in enumerate(zip(times, resources, strict=True)):
                    raw = (source / f"{t['mode']}-{t['jobs']}.json").read_bytes()
                    if t["digest"] != sha256(raw).hexdigest():
                        raise ValueError("nondeterministic")
                    if n in (0, 4):
                        dest = root / (name if n == 0 else name + "-control")
                        dest.mkdir()
                        (dest / f"{t['mode']}-{t['jobs']}.json").write_bytes(raw)
                        obj = json.loads(line)
                        with (dest / "time.csv").open("x") as f:
                            writer = csv.DictWriter(
                                f, fieldnames=t.keys(), lineterminator="\n"
                            )
                            writer.writeheader()
                            writer.writerow(dict(t, run="0"))
                        (dest / "resources.jsonl").write_text(
                            r.encode(dict(obj, run=0)) + "\n"
                        )
                    print(
                        r.encode(
                            dict(
                                name=name,
                                time=t,
                                raw=json.loads(line),
                                rows=json.loads(raw) if 0 < n < 4 else None,
                            )
                        ),
                        file=out,
                        flush=True,
                    )
    check(root, root / "clock.jsonl")


def check(root, clock):
    # Reuse the older ten-process protocol against the new raw data.
    original.HERE = root.parent
    if root.name != "runs":
        raise ValueError("name the raw output directory runs")
    original.check(clock)


if __name__ == "__main__":
    if sys.argv[1] == "--check":
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        record(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
