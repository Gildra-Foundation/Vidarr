"""Read frozen CSVs. Only 3.6/3.6 has a matched historical comparison."""

import csv
from math import hypot
from pathlib import Path
import sys


def pair(source):
    low, high = csv.DictReader(source)
    if [(r["case"], r["rating"], r["seconds"], r["armor"]) for r in (low, high)] != [
        ("112224", str(v), "150", "0") for v in (0, 550)
    ]:
        raise ValueError("unexpected inputs")
    return low, high


def main():
    directory = Path(sys.argv[1])
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(
        "periods,dps_low,dps_high,change_low,change_high,gain_pct,change_pp,reference_gain_pct,reference_se_pp,residual_pp,residual_se_pp".split(
            ","
        )
    )
    for speeds in ("36-26", "26-36", "36-36"):
        with (directory / "before" / f"{speeds}.csv").open() as source:
            old = pair(source)
        with (directory / "after" / f"{speeds}.csv").open() as source:
            current = pair(source)
        for a, b in zip(old, current, strict=True):
            for key in (
                "seed",
                "groups",
                "entries",
                "race",
                "strength",
                "effective_armor",
            ):
                if a[key] != b[key]:
                    raise ValueError(f"{speeds}: mismatch in {key}")
        dps = [float(r["dps"]) for r in current]
        gain = float(current[1]["gain_pct"])
        delta = [dps[i] - float(r["dps"]) for i, r in enumerate(old)]
        row = [speeds, *dps, *delta, gain, gain - float(old[1]["gain_pct"])]
        if speeds == "36-36":
            base, hi = pair(sys.stdin)
            a, b = float(base["dps"]), float(hi["dps"])
            reference = 100 * (b / a - 1)
            error = 100 / a * hypot(float(hi["se"]), b / a * float(base["se"]))
            combined = hypot(float(current[1]["gain_se_pp"]), error)
            out.writerow([*row, reference, error, gain - reference, combined])
        else:
            out.writerow([*row, "", "", "", ""])


if __name__ == "__main__":
    main()
