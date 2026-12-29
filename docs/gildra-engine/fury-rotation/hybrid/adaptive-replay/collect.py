"""One fixed-length control and an independent predeclared test of shorter checks."""

import csv
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "market-retry"))
from replay import cases, r

CASE = dict((name, case) for name, case, _ in cases())["equipped"]
SEED = 97531231
N = 32768


def selected():
    with (HERE.parent / "precision-cost/requests.csv").open() as stream:
        ids = [
            int(row["job"])
            for row in csv.DictReader(stream)
            if row["case"] == "sync-equipped" and row["k24"] == "2"
        ]
    if ids != [0, 1, 5, 6, 7, 11, 12, 17, 20, 29, 41]:
        raise ValueError(ids)
    return [[i for i in ids if i % 3 == actor] for actor in range(3)]


def collect(mode, exe, out):
    if mode == "fixed":
        return r.record(
            exe,
            out,
            profiles=CASE.PROFILES,
            seeds=CASE.SEEDS,
            series=lambda: [("plate", range(14), 3)],
            memory_mib=160,
        )
    if mode != "holdout":
        raise ValueError(mode)
    out.mkdir()
    r.GROUPS = N
    for actor, jobs in enumerate(selected()):
        r.record(
            exe,
            out / str(actor),
            profiles=[CASE.PROFILES[actor]],
            seeds={"plate": SEED + actor},
            series=lambda: [("plate", [i // 3 for i in jobs], 3)],
            memory_mib=160,
        )


if __name__ == "__main__":
    collect(sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]))
