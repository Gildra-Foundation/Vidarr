"""Count exact entry ranks on scored inputs only. No imports from the engine."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TRAITS = HERE.parents[4] / "standalone/retail-formulas/data/talents.jsonl"
BRANCH = {61: "Thane", 60: "Slayer"}
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def check(ok, why):
    if not ok:
        raise ValueError(why)


def rows(path):
    with (HERE / path).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def decode(code, level, order, nodes):
    raw = sum(ALPHABET.index(c) << (6 * i) for i, c in enumerate(code))

    def take(n=1):
        nonlocal raw
        val = raw & ((1 << n) - 1)
        raw >>= n
        return val

    check(
        take(152).to_bytes(19, "little").hex()
        == "02480092c50ed2d1c8cf709d5bec22e17167dd",
        "header",
    )
    active = {}
    branch = None
    for i in order:
        if not take():
            continue
        paid = take()
        rank = take(6) if paid and take() else None
        index = take(2) if paid and take() else 0
        group = nodes[i]
        if i == 110412:
            # One FULL flag covers all available stages of Rampaging Berserker.
            remaining = rank or {81: 1, 90: 4}[level]
            for t in group:
                if not remaining:
                    break
                count = min(remaining, t["ranks"])
                active[t["entry"]] = count
                remaining -= count
            check(remaining == 0, "apex")
        else:
            t = group[index]
            check(paid != (72 in t["granted"]), i)
            active[t["entry"]] = rank or t["ranks"]
            if i == 99852:
                branch = BRANCH[t["hero"]]
    check(raw == 0 and branch, "missing selector or trailing data")
    return branch, active


def main():
    order = set()
    nodes = defaultdict(list)
    traits = {}
    for t in map(json.loads, TRAITS.read_text().splitlines()):
        if t["tree"] not in (1, 2, 3, 4) or not {71, 72, 73}.intersection(t["specs"]):
            continue
        order.add(t["node"])
        if 72 in t["specs"]:
            nodes[t["node"]].append(t)
            traits[t["entry"]] = t
    order = sorted(order)
    check((len(order), len(nodes), len(traits)) == (209, 107, 124), "catalog")
    cases = {
        r["name"]: r for r in rows("../graph-cases/cases.tsv") if r["legal"] == "1"
    }
    expected = {
        (c, key)
        for key, r in cases.items()
        for c in (["Elkardia"] if r["level"] == "81" else ["Mid1", "Mid2"])
    }
    check((len(cases), len(expected)) == (240, 349), "cases")
    hits = Counter()
    unique = defaultdict(set)
    for row in rows("../path-scores/scores.tsv"):
        if row["stage"] != "scored":
            continue
        name = row["case"]
        expected.remove((row["control"], name))
        case = cases[name]
        branch, active = decode(case["talents"], int(case["level"]), order, nodes)
        check(row["branch_or_reason"] == branch, name)
        observed = 0
        for entry, rank in active.items():
            t = traits[entry]
            if t["hero"] and BRANCH[t["hero"]] != branch:
                check(72 in t["granted"], "inactive purchase")
                continue
            check(1 <= rank <= t["ranks"], "rank")
            observed += t["tree"] != 4
            hits[entry, rank, branch] += 1
            unique[entry, rank].add(name)
        if name.startswith("reference-"):
            check(observed == {81: 68, 90: 75}[int(case["level"])], name)
    check(not expected, "unscored cases")
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(
        [
            "tree",
            "node",
            "entry",
            "name",
            "rank",
            "distinct_exports",
            "scored",
            "Thane",
            "Slayer",
        ]
    )
    for entry, t in traits.items():
        tree = {1: "class", 2: "spec", 3: BRANCH.get(t["hero"]), 4: "selector"}[
            t["tree"]
        ]
        for rank in range(1, t["ranks"] + 1):
            counts = [
                (
                    hits[entry, rank, b]
                    if not t["hero"] or b == BRANCH[t["hero"]]
                    else None
                )
                for b in BRANCH.values()
            ]
            out.writerow(
                [
                    tree,
                    t["node"],
                    entry,
                    t["name"] if t["tree"] != 4 else BRANCH[t["hero"]],
                    rank,
                    len(unique[entry, rank]),
                    sum(n for n in counts if n is not None),
                    *counts,
                ]
            )


if __name__ == "__main__":
    main()
