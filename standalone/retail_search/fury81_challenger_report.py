"""Audit the wider purchase set separately from the M81 timing comparison."""

import argparse
import json
from pathlib import Path

from .fury81_picker import expanded
from .fury81_hybrid import partition
from .fury81_screen import commands, plans
from .fury81_thane_union import table
from .fury81_stats import METADATA
from .fury_report import write

STEM = "fury81-challengers-m105"


def coverage(original, market):
    if (
        any(
            original[k] != market[k]
            for k in ("snapshot", "realm", "counts", "slots", "total")
        )
        or original["rows"] != market["rows"][: len(original["rows"])]
    ):
        raise ValueError("lost original receipt")

    def lots(m):
        return {part["auction"] for r in m["rows"] for part in r["parts"]}

    before = lots(original)
    after = lots(market)
    if len(after) != market["counts"]["potential"] or not before <= after:
        raise ValueError("missing higher lot")
    return dict(
        snapshot=market["snapshot"],
        realm=market["realm"],
        prior_receipts=len(original["rows"]),
        receipts=len(market["rows"]),
        prior_lots=len(before),
        lots=len(after),
        commands=len({commands(r) for r in market["rows"]}),
        excluded_unique=market["conflicts"],
    )


def run(folder, challengers, out):
    normal = plans(folder)
    wider = expanded(challengers)
    rows = [coverage(a, b) for a, b in zip(normal, wider, strict=True)]
    jobs = {commands(r): r for m in wider for r in m["rows"]}
    gear = json.loads((folder / "owned.json").read_bytes())["gear"]
    # Count static equivalence classes only. Retained weapons contribute the
    # same oil amounts on every row. Do not feed these buffed inputs to combat.
    if any(
        p["slot"] in ("main_hand", "off_hand")
        for r in jobs.values()
        for p in r["parts"]
    ):
        raise ValueError("unexpected weapon replacement")
    inputs, forced = partition(jobs, table(folder, METADATA), gear)
    print(
        "commands",
        len(jobs),
        "distinct actor lines",
        len(set(inputs.values())),
        "forced",
        len(forced),
    )
    out.mkdir(exist_ok=True, parents=True)
    write(out / (STEM + "-markets.csv"), rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("folder", "challengers", "out"):
        p.add_argument(key, type=Path)
    run(**vars(p.parse_args()))
