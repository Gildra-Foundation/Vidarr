"""Additional queues with predeclared seeds, separate from the regression case."""

from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "focus-queue"))
import run

SEEDS = (67122902, 67122903)


if __name__ == "__main__":
    exe, root = map(Path, sys.argv[1:])
    root.mkdir()
    for seed in SEEDS:
        run.SEED = seed
        run.run(exe.resolve(), root / str(seed))
