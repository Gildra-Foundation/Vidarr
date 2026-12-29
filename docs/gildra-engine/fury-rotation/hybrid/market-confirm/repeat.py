"""Rerun all 42 requests in fresh processes and reject changed row output."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "equipped-market"
sys.path.insert(0, str(BASE))
from series import PROFILES, SEEDS, reference


def repeat(exe, out, times, memory_mib=None):
    reference.record(
        exe,
        out,
        profiles=PROFILES,
        series=lambda: (("plate", range(14), 3) for _ in range(times)),
        seeds=SEEDS,
        memory_mib=memory_mib,
    )
    expected = next((BASE / "runs").glob("plate-0+*.json"))
    if expected.read_bytes() != (out / expected.name).read_bytes():
        raise ValueError("nonidentical job output")


if __name__ == "__main__":
    repeat(
        Path(sys.argv[1]).resolve(),
        Path(sys.argv[2]),
        int(sys.argv[3]),
        int(sys.argv[4]) if len(sys.argv) > 4 else None,
    )
