"""Check the same memory setting after integrating all racial formulas."""

import csv
import gzip
from hashlib import sha256
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "focus-queue"))
import run

run.SEED = 67122903
reference = HERE.parent / "focus-both/holdout" / str(run.SEED)


def validate(method, path):
    (t,) = csv.DictReader(path.read_text().splitlines())
    data = reference / method / "queue.json.gz"
    if (
        t["digest"] != sha256(gzip.decompress(data.read_bytes())).hexdigest()
        or not 0 < int(t["rss_kib"]) <= 192 * 1024
    ):
        raise ValueError(method)
    print(
        method,
        "wall",
        round(float(t["wall_s"]), 4),
        "cpu",
        round(float(t["user_s"]) + float(t["sys_s"]), 4),
        "peak",
        round(int(t["rss_kib"]) / 1024, 4),
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        if os.environ.get("MALLOC_ARENA_MAX") != "2":
            raise ValueError("use two arenas")
        dest = Path(sys.argv[2])
        run.run(Path(sys.argv[1]).resolve(), dest)
        for method in ("full", "focus"):
            for name in ("resources.jsonl", "queue.json.gz"):
                if (dest / method / name).read_bytes() != (
                    reference / method / name
                ).read_bytes():
                    raise ValueError((method, name))
            validate(method, dest / method / "time.csv")
    else:
        for method in ("full", "focus"):
            validate(method, HERE / (method + ".csv"))
