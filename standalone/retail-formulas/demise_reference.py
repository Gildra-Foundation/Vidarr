"""One-target controls isolating four additional Slayer talents."""

import csv
from concurrent.futures import ThreadPoolExecutor
import sys
from storm_reference import actions as storm
from rage_reference import reference

EXTRA = {
    117381: "show_no_mercy",
    117407: "overwhelming_blades",
    117385: "imminent_demise",
    117406: "reap_the_storm",
}


def actions(extra):
    args = storm(3)
    hero = next(i for i, s in enumerate(args) if s.startswith("hero_talents="))
    args[hero] += "".join(
        f"/{name}:1" for bit, name in enumerate(EXTRA.values()) if extra & (1 << bit)
    )
    return args


def evaluate(case):
    extra, seconds, rating = case
    return dict(
        mask=63,
        **reference(
            (seconds, rating),
            extra=actions(extra),
            seed_offset=450000 + extra * 1000,
            demise=True,
        ),
        extra=extra,
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        rows = list(
            pool.map(
                evaluate,
                [
                    (extra, s, r)
                    for extra, s in [
                        (1, 210),
                        (2, 210),
                        (4, 210),
                        (7, 210),
                        (15, 210),
                        (15, 95),
                    ]
                    for r in [0, 550]
                ],
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
