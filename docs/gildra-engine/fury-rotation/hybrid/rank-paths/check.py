"""Audit the saved exports with a constructive graph walk and a second bit reader."""

import csv
from collections import Counter, defaultdict
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "graph-cases"))
sys.path.insert(0, str(HERE.parent / "path-coverage"))
import audit
from corpus import TALENTS, TRAITS, Tree, pinned, require
from test_corpus import COST, purchase


def main(raw, source):
    tree = Tree(raw)
    nodes = defaultdict(list)
    order = set()
    for t in pinned(TRAITS, TALENTS):
        if t["tree"] in (1, 2, 3, 4) and {71, 72, 73}.intersection(t["specs"]):
            order.add(t["node"])
            if 72 in t["specs"]:
                nodes[t["node"]].append(t)
    require(sorted(order) == tree.order, "class tree")
    with (HERE.parent / "path-coverage/ranks.csv").open() as stream:
        gaps = {
            (branch, int(r["entry"]), int(r["rank"]))
            for r in csv.DictReader(stream)
            for branch in audit.BRANCH.values()
            if r[branch] == "0"
        }
    with source.open() as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        require(
            reader.fieldnames == "name level legal talents category".split(), "fields"
        )
        rows = list(reader)
    seen = {r["talents"] for r in audit.rows("../graph-cases/cases.tsv")}
    combos = {}
    counts = Counter()
    for row in rows:
        code = row["talents"]
        name = row["name"]
        require(
            (row["legal"], row["level"], row["category"]) == ("1", "90", "rank"), name
        )
        require(code not in seen, name)
        seen.add(code)
        build = tree.decode(code)
        require(
            tree.export(build) == code and purchase(tree, build, 90) == COST[90], name
        )
        branch, active = audit.decode(code, 90, sorted(order), nodes)
        label, entry, rank = name.split("-")
        entry, rank = int(entry), int(rank)
        require(branch == label and active.get(entry) == rank, name)
        gaps.remove((branch, entry, rank))
        require({112261, 112265, 112277, 112281} <= active.keys(), name)
        counts[branch] += 1
        # The same export must fail when Bloodthirst is removed.
        broken = build.copy()
        del broken[90392]
        require(purchase(tree, broken, 90) is None, name)
        if branch == "Thane":
            require({112205, 117382, 117413} <= active.keys(), name)
            require(len({117394, 118833} & active.keys()) == 1, name)
            broken = build.copy()
            del broken[90343]
            require(purchase(tree, broken, 90) is None, name)
            if entry in (112285, 117382, 117394, 118833):
                pair = (build.pop(90415).choice, build.pop(94797).choice)
                combos[pair] = build
    require(not gaps and counts == {"Thane": 13, "Slayer": 12}, "missing targets")
    require(set(combos) == {(0, 0), (0, 1), (1, 0), (1, 1)}, "paired coverage")
    require(all(b == combos[0, 0] for b in combos.values()), "unrelated changes")
    print("new exports with full budgets and exact branch/entry/rank", len(rows))
    print("paired Thane combinations differing only at 90415 and 94797", len(combos))
    print(
        "rejected without Bloodthirst",
        len(rows),
        "without Thunder Clap",
        counts["Thane"],
    )


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
