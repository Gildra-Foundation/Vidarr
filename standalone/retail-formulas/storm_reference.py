"""Full Slayer action list on the restricted weapon-only control, pinned Live."""

import csv
from concurrent.futures import ThreadPoolExecutor
import sys
from execute_reference import build, priorities
from rage_reference import reference

HERO = {117417: "unrelenting_onslaught", 117383: "culling_cyclone"}


def actions(hero):
    extra = [build(63) + "/odyns_fury:1/bladestorm:1", "class_talents=storm_bolt:1"]
    if hero:
        extra.append(
            "hero_talents="
            + "/".join(
                f"{name}:1"
                for bit, name in enumerate(HERO.values())
                if hero & (1 << bit)
            )
        )
    return [*extra, *priorities(True, True, True, True)]


def evaluate(case):
    hero, seconds, rating = case
    return dict(
        mask=63,
        **reference(
            (seconds, rating), extra=actions(hero), seed_offset=330000 + hero * 10000
        ),
        hero=hero,
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        rows = list(
            pool.map(
                evaluate,
                [(h, s, r) for h in [0, 1, 3] for s in [95, 210] for r in [0, 550]],
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
