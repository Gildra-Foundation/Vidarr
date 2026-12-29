"""Repeat all requests on raw inputs after the Slayer retry fix."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "equipped-market"))
import series

r = series.reference


def cases():
    yield "pinned", r, HERE.parent / "party-market/runs"
    yield "equipped", series, HERE.parent / "equipped-market/runs"


def collect(exe, root):
    root.mkdir()
    for name, case, _ in cases():
        r.record(
            exe,
            root / name,
            profiles=case.PROFILES,
            seeds=case.SEEDS,
            series=lambda: [("plate", range(14), 3)],
            memory_mib=160,
        )


if __name__ == "__main__":
    collect(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
