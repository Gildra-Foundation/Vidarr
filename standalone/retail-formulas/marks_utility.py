"""Remove utility selections only, keeping the six SimC combat streams fixed."""

import csv
from concurrent.futures import ThreadPoolExecutor
import sys
from pathlib import Path
from marks_sources import sample, RATINGS, SOURCES
from marks_batch import MID2_CLASS

DAMAGE = (
    "precision_strikes",
    "serrated_tips",
    "unnatural_causes",
    "specialized_arsenal",
    "trigger_finger",
    "keen_eyesight",
    "combat_experience",
)


def check(sim, row):
    cls = "/".join(t for t in MID2_CLASS.split("/") if t.split(":")[0] in DAMAGE)
    if len(cls.split("/")) != len(DAMAGE):
        raise ValueError("Missing class talent")
    values = sample(
        (sim, row["build"], cls, [int(row[k]) for k in RATINGS], int(row["seed"]))
    )
    if values[2] == row["code"]:
        raise ValueError("Utility removal did not change the talent string")
    for k, v in zip((*SOURCES, "dps", "se"), values[11:], strict=True):
        if float(row[k]) != v:
            raise ValueError((row["seed"], k, row[k], v))
    return row["seed"], values[2], values[-2]


if __name__ == "__main__":
    with Path("tests/marks_class.csv").open() as f:
        rows = [r for r in csv.DictReader(f) if r["class"] == MID2_CLASS]
    if len(rows) != 6:
        raise ValueError("Incomplete MID2 controls")
    with ThreadPoolExecutor(4) as pool:
        for record in pool.map(lambda row: check(sys.argv[1], row), rows):
            print(*record, flush=True)
