"""One-target controls with the same Slayer priorities and varied Execute ranks."""

from concurrent.futures import ThreadPoolExecutor
import csv
import sys
from slayer_reference import priorities
from charge_reference import talents
from rage_reference import reference

EXECUTE = {112300: "improved_execute", 112279: "massacre", 112301: "sudden_death"}


def build(mask):
    return talents(mask & 7) + "".join(
        f"/{name}:1"
        for bit, name in enumerate(EXECUTE.values(), 3)
        if mask & (1 << bit)
    )


def evaluate(case):
    mask, rating = case
    return dict(
        mask=mask,
        **reference(
            (180, rating),
            extra=[build(mask), *priorities(True, True)],
            seed_offset=100000 + mask * 1000,
        ),
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        rows = list(
            pool.map(
                evaluate,
                [(mask, r) for mask in [7, 15, 31, 39, 47, 63] for r in [0, 550]],
            )
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
