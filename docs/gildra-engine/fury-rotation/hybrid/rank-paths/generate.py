"""Generate one full-budget level-90 export per missing branch/entry/rank."""

import csv
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "graph-cases"))
from corpus import APEX, LIMITS, SELECTOR, Pick, Tree, require

LEVEL = 90
# MID1 supplies both non-hero trees. Rewire descendants that require a
# full parent, then spend any released points without touching the target.
# Each value is (removed nodes, new or modified picks).
FULL = Pick()
ONE = Pick(1)
SECOND = Pick(choice=1)
CHANGES = {
    112214: ((), {90351: SECOND}),
    112224: ((108544,), {90360: ONE}),
    112233: ((90347,), {90366: ONE, 110118: FULL}),
    112235: ((), {90368: ONE}),
    112241: ((), {90375: FULL, 90374: FULL}),
    112248: ((108543,), {90381: ONE}),
    118853: ((), {90343: FULL, 95959: FULL}),
    134213: ((), {108674: SECOND}),
    112266: ((90402,), {90397: ONE, 109969: FULL, 109962: FULL}),
    112292: ((109968,), {90421: ONE}),
    112299: ((90387,), {90428: ONE, 90405: FULL, 109969: FULL}),
    136448: ((109968,), {APEX: Pick(2), 90421: FULL, 109963: FULL}),
    137003: ((), {APEX: Pick(2), 90421: FULL}),
    # The Thane setup above the individual substitutions selects these.
    112285: ((), {}),
    117382: ((), {}),
    117394: ((), {}),
    118833: ((), {}),
}


def cost(tree, build):
    paid = Counter()
    for i, p in build.items():
        if p.paid and i != SELECTOR:
            node = tree.nodes[i]
            paid[node.tree] += p.partial or node.cap(LEVEL)
    return tuple(paid[i] for i in (1, 2, 3))


def construct(tree, branch, entry):
    build = tree.base[LEVEL].copy()
    if branch == "Thane":
        # Complete Elkardia's hero tree with the Thunder Clap chain.
        build = {i: p for i, p in build.items() if tree.nodes[i].tree <= 2}
        build.update(
            {i: p for i, p in tree.base[81].items() if tree.nodes[i].tree >= 3}
        )
        build.update({90343: FULL, 94816: FULL, 94785: FULL})
        build[94797] = SECOND if entry in (117382, 118833) else FULL
        if entry not in (117394, 118833):
            build[90415] = FULL
    remove, add = CHANGES[entry]
    for i in remove:
        del build[i]
    build.update(add)
    delta = cost(tree, build)[0] - LIMITS[LEVEL][0]
    if delta > 0:
        for i in (110119, 90355)[:delta]:
            del build[i]
    elif delta < 0:
        for i in (90375, 90351)[:-delta]:
            build[i] = FULL
    return build


def gaps():
    with (HERE.parent / "path-coverage/ranks.csv").open() as f:
        rows = list(csv.DictReader(f))
    for branch in ("Thane", "Slayer"):
        for row in rows:
            if row[branch] == "0":
                yield branch, int(row["entry"]), int(row["rank"])


def cases(tree):
    seen = set()
    for branch, entry, rank in gaps():
        name = f"{branch}-{entry}-{rank}"
        build = construct(tree, branch, entry)
        code = tree.export(build)
        decoded = tree.decode(code)
        require(code not in seen and decoded == build, name)
        seen.add(code)
        status = tree.classify(decoded, LEVEL)
        require(status == "valid", (name, status))
        require(cost(tree, decoded) == LIMITS[LEVEL], (name, cost(tree, decoded)))
        yield name, LEVEL, 1, code, "rank"


def main(raw, output):
    rows = list(cases(Tree(raw)))
    counts = Counter(row[0].split("-")[0] for row in rows)
    require(counts == {"Thane": 13, "Slayer": 12}, counts)
    with output.open("w") as out:
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        writer.writerow("name level legal talents category".split())
        writer.writerows(rows)
    print(
        "full budgets",
        LIMITS[LEVEL],
        "level",
        LEVEL,
        "Thane",
        counts["Thane"],
        "Slayer",
        counts["Slayer"],
    )


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
