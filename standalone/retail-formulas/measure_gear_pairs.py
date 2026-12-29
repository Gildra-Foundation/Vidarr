"""Audit pairwise screening decisions against a locked two-round run."""

import argparse
import csv
from math import isclose
from pathlib import Path
from measure_fury_static_screen import require
from measure_gear_selection import (
    cases,
    run,
    observations,
    summary,
    check as check_reference,
)

REFERENCE = (
    Path(__file__).resolve().parents[2]
    / "docs/gildra-engine/fury-rotation/hybrid/gear-selection/runs"
)


def trials():
    for _, fixture, realm, old, trial, seed in cases():
        if old != "confirm":
            continue
        modes = ("paired", "adaptive") if trial % 2 else ("adaptive", "paired")
        for mode in modes:
            yield f"{realm}-{mode}-{trial}.tsv", fixture, realm, mode, trial, seed


def validate_pairs(data, reference):
    lines = data.decode().splitlines()
    require(len(lines) > 2, "empty paired report")
    extra = ["pick_index", "vs_pick_pct", "vs_pick_se_pp"]
    require(lines[1].split("\t")[-3:] == extra, "columns")
    stripped = [lines[0]] + [line.rsplit("\t", 3)[0] for line in lines[1:]]
    control = reference.decode().splitlines()
    require(stripped == control[: len(stripped)], "rounds changed")
    repeat, winner = pair_decision(data)
    confirmed = next(
        line.split("\t")[2] for line in control if line.startswith("refined\t1\t")
    )
    return repeat, winner == confirmed


def pair_decision(data, combined=False):
    lines = data.decode().splitlines()
    extra = ["pick_index", "vs_pick_pct", "vs_pick_se_pp"]
    require(lines[1].split("\t")[-3:] == extra, "pair fields")
    rows = list(csv.DictReader(lines[1:], delimiter="\t"))
    require(all(None not in row and None not in row.values() for row in rows), "ragged")
    require(len(rows) >= 11 and rows[0]["stage"] == "static", "missing shortlist")
    frozen = rows[0]["index"]
    require(
        all(row[k] == "-" for row in rows if row["stage"] == "static" for k in extra),
        "leak",
    )
    repeat = None
    winner = None
    for stage in ("pick", "refined"):
        group = [r for r in rows if r["stage"] == stage]
        if stage == "refined":
            require(bool(group) == repeat, "repeat decision")
            if not group:
                break
        require(len(group) == 6, "cohort")
        leader = next(r for r in group if r["index"] == frozen)
        base = float(leader["dps"])
        overlap = False
        for row in group:
            require(row["pick_index"] == frozen, "changed pick")
            ratio = float(row["dps"]) / base
            g, e = float(row["vs_pick_pct"]), float(row["vs_pick_se_pp"])
            require(isclose(g, 100 * (ratio - 1), abs_tol=1e-8, rel_tol=0), "ratio")
            a = 100 * float(row["se"]) / base
            b = 100 * ratio * float(leader["se"]) / base
            require(0 <= e and abs(a - b) - 1e-8 <= e <= a + b + 1e-8, "spread")
            if row["index"] != frozen:
                overlap |= g + 2 * e >= 0
            else:
                require(e <= 1e-8, "self")
        winner = group[0]["index"]
        if stage == "pick":
            if combined and winner != frozen:
                repeat = any(r["contender"] == "1" for r in group[1:])
            else:
                repeat = winner != frozen or overlap
    return repeat, winner


def check(folder):
    check_reference(REFERENCE)
    costs = {}
    for (name, realm, mode, trial, _), data, cost in observations(folder, trials):
        if mode == "adaptive":
            require(data == (REFERENCE / name).read_bytes(), "regression")
        else:
            reference = (REFERENCE / f"{realm}-confirm-{trial}.tsv").read_bytes()
            repeat, match = validate_pairs(data, reference)
            print(name, "repeat", repeat, "agrees with confirmation", match)
        costs.setdefault((realm, mode), []).append(cost)
    summary(costs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("BINARY", "NEW_FOLDER"))
    mode.add_argument("--check", type=Path)
    args = parser.parse_args()
    if args.run:
        run(*args.run, schedule=trials)
    check(args.check or args.run[1])
