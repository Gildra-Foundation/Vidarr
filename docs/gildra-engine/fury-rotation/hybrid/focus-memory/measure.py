"""Paired cold calls. Keep the queue, workers and Rust binary unchanged."""

import csv
from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "focus-queue"))
from run import r, collect, measure, N, F

SEED = 67122903


def bench(exe, target):
    if any(v in os.environ for v in ("MALLOC_ARENA_MAX", "GLIBC_TUNABLES")):
        raise ValueError("use an untuned parent")
    r.GROUPS = N

    def call(args):
        return measure(
            args[:-14]
            + ["--priority", "enrage", "--final-groups", str(F), "--focus-final"]
            + args[-14:]
        )

    r.measure = call
    writer = None
    for trial in range(3):
        for arenas in ((2, 0) if trial % 2 == 0 else (0, 2)):
            if arenas:
                os.environ["MALLOC_ARENA_MAX"] = str(arenas)
            else:
                os.environ.pop("MALLOC_ARENA_MAX", None)
            with tempfile.TemporaryDirectory() as work:
                folder = Path(work) / "out"
                r.record(
                    exe,
                    folder,
                    profiles=collect.PROFILES,
                    seeds={"plate": SEED},
                    memory_mib=192,
                    series=lambda: [("plate", range(14), 3)],
                )
                (time,) = csv.DictReader((folder / "time.csv").read_text().splitlines())
                resources = sha256(
                    (folder / "resources.jsonl").read_bytes()
                ).hexdigest()
                row = dict(
                    trial=trial, arenas=arenas or "default", resources=resources, **time
                )
                if writer is None:
                    writer = csv.DictWriter(target, row, lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                target.flush()
                print(row, flush=True)


if __name__ == "__main__":
    with Path(sys.argv[2]).open("x") as target:
        bench(Path(sys.argv[1]).resolve(), target)
