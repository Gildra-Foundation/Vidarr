"""Paired gain errors within each run, independent seeds across runs."""

import csv
from math import hypot
from pathlib import Path
import sys
from verify import raw, verify


def intervals(root):
    summary = verify(root)
    a, b = raw(root)
    for result, x, y in zip(summary, a, b, strict=True):
        controls = {r["index"]: r for r in y["control"]["ranking"]}
        for row in x[result["stage"]]["ranking"]:
            i = row["index"]
            other = controls[i]
            delta = row["gain_pct"] - other["gain_pct"]
            error = hypot(row["se_pp"], other["se_pp"])
            yield dict(
                profile=result["profile"],
                index=i,
                leader=int(i == result["plate_leader"]),
                plate_dps=row["dps"],
                plate_half95=1.96 * row["se"],
                control_dps=other["dps"],
                control_half95=1.96 * other["se"],
                gain_pct=row["gain_pct"],
                control_gain_pct=other["gain_pct"],
                delta_pp=delta,
                delta_se_pp=error,
                delta_half95_pp=1.96 * error,
                outside=int(abs(delta) > 1.96 * error),
            )


if __name__ == "__main__":
    rows = list(intervals(Path(sys.argv[1])))
    out = csv.DictWriter(sys.stdout, rows[0], lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
