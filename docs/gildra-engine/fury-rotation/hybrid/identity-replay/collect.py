"""Launch cold processes from retail-market, with preselection before the control."""

import csv
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "party-market"))
import record as r

INPUT = HERE.parent / "independent-market/inputs"
CASES = list(csv.DictReader((INPUT / "cases.csv").read_text().splitlines()))
PROFILES = [INPUT / row["profile"] for row in CASES]


def collect(mode, exe, out):
    if len(PROFILES) != 16 or any(
        sha256(p.read_bytes()).hexdigest() != c["sha256"]
        for p, c in zip(PROFILES, CASES)
    ):
        raise ValueError("input drift")
    if mode == "coverage":
        # Deployment smoke checks only. Run at two different queue widths.
        r.GROUPS = 32
        series = [("plate", range(14), n) for n in (3, 1)]
    elif mode == "precision":
        r.GROUPS = 4096
        series = [
            (method, [11], 3)
            for method in ["plate", "control", "plate", "control", "plate", "control"]
        ]
    else:
        raise ValueError(mode)
    r.record(exe, out, profiles=PROFILES, series=lambda: series, memory_mib=192)


if __name__ == "__main__":
    collect(sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]))
