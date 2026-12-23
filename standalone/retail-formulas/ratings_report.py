"""Audit recorded predictions against both independently executed finals."""

import csv
from math import hypot, isfinite
from statistics import mean
from rating_search import NAMES, ROWS, top


def main():
    with open("ratings.csv") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != len(ROWS) or any(
        int(r["id"]) != i or tuple(int(r[n]) for n in NAMES) != ROWS[i]
        for i, r in enumerate(rows)
    ):
        raise ValueError("Incomplete or reordered input grid")

    def column(name):
        values = {i: float(r[name]) for i, r in enumerate(rows) if r[name]}
        if not all(isfinite(x) and x > 0 for x in values.values()):
            raise ValueError(name)
        return values

    rust = column("rust")
    simc = column("screen")
    if len(rust) != len(rows) or len(simc) != len(rows):
        raise ValueError("Missing score")
    print("Rust and SimC screens", top(rust), top(simc))
    error = [abs(100 * (rust[i] / simc[i] - 1)) for i in rust]
    delta = [abs(100 * (rust[i] / rust[0] - simc[i] / simc[0])) for i in rust if i != 0]
    print("DPS mean, max (%)", mean(error), max(error))
    print("delta mean, max (pp)", mean(delta), max(delta))
    for label, screen in [("hybrid", rust), ("full", simc)]:
        finals = column(label + "_final")
        se = column(label + "_se")
        if set(finals) != set(top(screen)) or set(se) != set(finals):
            raise ValueError(label)
        a, b = top(finals)[:2]
        print(
            label,
            top(finals),
            ROWS[a],
            finals[a],
            "gap",
            finals[a] - finals[b],
            "+/-",
            1.96 * hypot(se[a], se[b]),
        )
    print("winner in shortlist", top(column("full_final"))[0] in top(rust))


if __name__ == "__main__":
    main()
