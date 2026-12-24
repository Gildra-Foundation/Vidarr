"""SimC Slayer priorities with Execute and multiple targets."""

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from cleave_reference import scenario
from rage_reference import reference

CASES = [(waves, t, n) for waves in (0, 1) for t in range(4) for n in (2, 5, 6, 12)]


def measure(i, trials=3000):
    waves, t, n = CASES[i]
    args = scenario(n, (0, 1, 2, 4)[t], waves, execute=True)
    if t >= 1:
        args[0] += "/improved_execute:1/massacre:1"
    if t >= 2:
        args[0] += "/sudden_death:1/deep_wounds:1"
    d = reference((90, 0), extra=args, seed_offset=45000000 + i, trials=trials)
    return dict(
        waves=waves,
        talent=t,
        targets=n,
        **{
            key: d.get(key, 0)
            for key in (
                "seed",
                "dps",
                "se",
                "execute_mh",
                "execute_oh",
                "deep_wounds",
                "rend",
                "executes",
                "spent",
                "procs",
                "rage",
                "rampages",
                "spins",
            )
        }
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(measure, range(len(CASES))))
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
