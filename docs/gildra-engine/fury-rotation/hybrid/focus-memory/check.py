"""Keep allocator measurements separate from solver work and decision equality."""

import csv
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys

SRC = Path(__file__).resolve().parent.parent / "focus-both/holdout/67122903/focus"


def check(path):
    (ref,) = csv.DictReader((SRC / "time.csv").read_text().splitlines())
    digest = sha256((SRC / "resources.jsonl").read_bytes()).hexdigest()
    rows = list(csv.DictReader(path.read_text().splitlines()))
    order = [
        (str(i), v)
        for i in range(3)
        for v in (("2", "default") if i != 1 else ("default", "2"))
    ]
    if [(t["trial"], t["arenas"]) for t in rows] != order:
        raise ValueError("trial order")
    for row in rows:
        if not (
            all(row[k] == ref[k] for k in ("run", "mode", "jobs", "resident", "digest"))
            and row["resources"] == digest
            and 0 < int(row["rss_kib"])
            and float(row["wall_s"]) > 0
            and float(row["user_s"]) > 0
            and float(row["sys_s"]) >= 0
        ):
            raise ValueError(row)
    for mode in ("default", "2"):
        selected = [t for t in rows if t["arenas"] == mode]
        wall = [float(t["wall_s"]) for t in selected]
        cpu = [float(t["user_s"]) + float(t["sys_s"]) for t in selected]
        rss = [int(t["rss_kib"]) / 1024 for t in selected]
        print(
            mode,
            "wall min/median/max",
            *(round(x, 4) for x in (min(wall), median(wall), max(wall)))
        )
        print(
            mode,
            "CPU median",
            round(median(cpu), 4),
            "RSS min/median/max",
            *(round(x, 4) for x in (min(rss), median(rss), max(rss))),
            "over",
            sum(x > 192 for x in rss)
        )
        if mode == "2" and max(rss) > 192:
            raise ValueError("RSS exceeds target with two arenas")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
