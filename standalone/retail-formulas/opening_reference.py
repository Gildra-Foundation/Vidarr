"""SimC chooses precombat, default and nested lists without an APL override."""

import csv
from concurrent.futures import ThreadPoolExecutor
import sys
from demise_reference import actions
from rage_reference import reference


def evaluate(case):
    extra = [s for s in actions(15) if "talents=" in s]
    return dict(
        mask=63,
        **reference(case, extra=extra, seed_offset=590000, demise=True, native=True),
        extra=15
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        rows = list(
            pool.map(evaluate, [(s, r) for s in (95, 150, 210) for r in (0, 550)])
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
