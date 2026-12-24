"""Live Slayer with Execute, Rend, Deep Wounds and varied hero talents."""

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from cleave_reference import scenario
from rage_reference import reference

CASES = [(waves, t, n) for waves in (0, 1) for t in range(3) for n in (2, 5, 8, 12, 24)]


def measure(i, trials=3000, seed_offset=47000000):
    waves, t, n = CASES[i]
    args = scenario(n, 4, waves, execute=True)
    args[0] += "/improved_execute:1/massacre:1/sudden_death:1/deep_wounds:1"
    hero = "hero_talents=slayers_dominance:1/show_no_mercy:1/imminent_demise:1"
    if t >= 1:
        hero += "/reap_the_storm:1"
    if t == 2:
        hero += "/overwhelming_blades:1/unrelenting_onslaught:1"
    d = reference(
        (90, 0),
        extra=[*args, hero],
        seed_offset=seed_offset + i,
        trials=trials,
        demise=True,
    )
    return dict(
        waves=waves,
        talent=t,
        targets=n,
        **{
            k: d[k]
            for k in (
                "seed",
                "dps",
                "se",
                "slayer",
                "reap",
                "execute_mh",
                "execute_oh",
                "deep_wounds",
                "rend",
                "whirlwind",
                "slayer_hits",
                "reaps",
                "executes",
                "executioner",
                "imminent",
                "rampage_reap",
                "rampage_reaps",
            )
        }
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        if sys.argv[2:] == ["--repeat"]:
            rows = list(pool.map(lambda i: measure(i, 12000, 49000000), (23, 26)))
        else:
            rows = list(pool.map(measure, range(len(CASES))))
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
