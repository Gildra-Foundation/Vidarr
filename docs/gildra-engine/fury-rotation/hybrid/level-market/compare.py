"""Compare already frozen forecasts for the same auctions and sample settings."""

from pathlib import Path
import csv
import json
import sys
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "cold"))
from check import JOBS, require, validate


def read(root, i):
    row = json.loads((root / "runs" / f"plate-{i}.json").read_bytes())
    validate(row, i, "plate", 56113, 4096)
    return row


def compare(current):
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(
        "job capture_realm_budget unique previous_id current_id previous_equipped_dps current_equipped_dps previous_gain_pct current_gain_pct purchase_mae_pp max_pp".split()
    )
    for i, key in enumerate(JOBS):
        a, b = (read(root, i) for root in [HERE.parent / "cold", current])
        for field in ("audit", "frozen"):
            require(a[field] == b[field], f"{i} different {field}")

        def index(r):
            return {p["index"]: p for p in r["checked"]["ranking"]}

        x, y = index(a), index(b)
        require(x.keys() == y.keys(), "different shortlists")
        old, new = (r["summary"]["leader"] for r in (a, b))
        delta = [abs(x[j]["gain_pct"] - y[j]["gain_pct"]) for j in x if j]
        out.writerow(
            [
                i,
                key,
                a["frozen"]["unique"],
                old,
                new,
                x[0]["dps"],
                y[0]["dps"],
                x[old]["gain_pct"],
                y[new]["gain_pct"],
                mean(delta),
                max(delta),
            ]
        )


if __name__ == "__main__":
    compare(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
