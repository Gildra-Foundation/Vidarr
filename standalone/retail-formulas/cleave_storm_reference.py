"""Slayer cooldowns in fixed groups and add waves."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
from cleave_reference import scenario
from rage_reference import reference

CASES = [(waves, t, n) for waves in (0, 1) for t in range(3) for n in (2, 5, 9, 24)]


def measure(i, trials=3000, first=10, seed=51000000):
    waves, t, n = CASES[i]
    args = scenario(n, 4, waves, execute=True, storm=True, odyn=t > 0, first=first)
    args[
        0
    ] += "/improved_execute:1/massacre:1/sudden_death:1/deep_wounds:1/bladestorm:1"
    if t:
        args[0] += "/odyns_fury:1"
    hero = "hero_talents=slayers_dominance:1/show_no_mercy:1/imminent_demise:1/reap_the_storm:1/overwhelming_blades:1/unrelenting_onslaught:1/culling_cyclone:1"
    if t == 2:
        hero += "/unhinged:1"
    args = [s + "/storm_bolt:1" if s.startswith("class_talents=") else s for s in args]
    d = reference(
        (90, 0),
        extra=[*args, hero],
        seed_offset=seed + i,
        trials=trials,
        demise=True,
        unhinged=True,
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
                "blade_mh",
                "blade_oh",
                "bolt",
                "storms",
                "hits",
                "bolts",
                "rage",
                "slayer",
                "whirlwind",
                "rend",
                "deep_wounds",
                "dot",
            )
        },
        odyn_mh=d.get("odyn_mh", 0) + d.get("odyn_dot", 0),
        odyn_oh=d.get("odyn_oh", 0),
        bt=d["bt"]
        + d["bloodthirst_bladestorm_unhinged"]
        + d["bloodbath_bladestorm_unhinged"],
        reap=d["reap"] + d.get("rampage_reap", 0),
        background=d["bloodthirst_bladestorm_unhinged_casts"]
        + d["bloodbath_bladestorm_unhinged_casts"]
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        if sys.argv[2:] == ["--early"]:
            rows = list(
                pool.map(lambda i: measure(i, 6000, 3, 53000000), range(20, 24))
            )
        else:
            rows = list(
                pool.map(
                    lambda i: (
                        measure(i)
                        if i < 12
                        else measure(i, 48000 if i == 17 else 12000, 10, 55000000)
                    ),
                    range(len(CASES)),
                )
            )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
