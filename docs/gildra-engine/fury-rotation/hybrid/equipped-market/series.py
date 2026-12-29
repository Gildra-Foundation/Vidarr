"""Preserve all fourteen shortlists first, then evaluate the full controls."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "party-market"))
import record as reference

PROFILES = [HERE / name for name in ("hero.simc", "MID1.simc", "MID2.simc")]
SEEDS = {"plate": 921753, "control": 11855249}
CONTROLS = (11, 7, 0)


def schedule():
    yield "plate", range(14), 3
    for i in CONTROLS:
        yield "plate", [i], 3
    for i in CONTROLS:
        yield "control", [i], 3
    yield "plate", range(14), 3
    yield "plate", range(14), 3


if __name__ == "__main__":
    reference.record(
        Path(sys.argv[1]).resolve(),
        Path(sys.argv[2]),
        profiles=PROFILES,
        series=schedule,
        seeds=SEEDS,
    )
