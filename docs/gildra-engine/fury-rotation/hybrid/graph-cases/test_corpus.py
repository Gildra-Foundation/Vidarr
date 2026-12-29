"""Cross-check each export by constructing a valid purchase order, then mutate rules."""

import csv
from collections import Counter
from pathlib import Path
import sys

import corpus
from corpus import APEX, SELECTOR, Pick, Tree, bits, require

HERE = Path(__file__).parent
COST = {81: {1: 31, 2: 31, 3: 10}, 90: {1: 34, 2: 34, 3: 13}}


def purchase(tree, build, level):
    selector = build.get(SELECTOR)
    if selector not in (Pick(), Pick(choice=1)):
        return None
    branch, root = [(61, 94803), (60, 94814)][selector.choice]
    full = {90325, 92538, root}
    if not full <= build.keys():
        return None
    todo = {}
    for i, pick in build.items():
        if i in (90325, 92538, 94803, 94814):
            if pick != Pick(paid=False):
                return None
        elif i != SELECTOR:
            node = tree.nodes[i]
            if not pick.paid or node.hero not in {0, branch}:
                return None
            cap = 1 if i == APEX and level == 81 else node.ranks
            if pick.partial not in (None, *range(1, cap)):
                return None
            todo[i] = pick.partial or cap

    # A purchased node can only unlock more nodes. Try every accessible
    # purchase until either all are made or the remaining ones are blocked.
    spent = Counter()
    while todo:
        before = len(todo)
        for i in sorted(todo):
            node = tree.nodes[i]
            if node.threshold > spent[node.tree]:
                continue
            if node.parents and not node.parents & full:
                continue
            if i in (94785, 94797, 94816) and 90343 not in full:
                continue
            spent[node.tree] += todo.pop(i)
            if spent[node.tree] > COST[level][node.tree]:
                return None
            if build[i].partial is None:
                full.add(i)
        if before == len(todo):
            return None
    return dict(spent)


def check_cases(tree):
    with (HERE / "cases.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    require(len(rows) == len({row["name"] for row in rows}) == 450, "count")
    require(len({(r["level"], r["talents"]) for r in rows}) == len(rows), "duplicate")
    samples = []
    counts = Counter()
    for row in rows:
        code = row["talents"]
        header = int(bits(code)[:152][::-1], 2).to_bytes(19, "little")
        require(header.hex() == "02480092c50ed2d1c8cf709d5bec22e17167dd", "header")
        build = tree.decode(code)
        require(tree.export(build) == code, "round trip")
        level = int(row["level"])
        legal = bool(int(row["legal"]))
        counts[legal] += 1
        label = tree.classify(build, level)
        spent = purchase(tree, build, level)
        require((label == "valid") == (spent is not None) == legal, row["name"])
        if not legal:
            require(label == row["category"], row["name"])
        if row["category"] in ("reference", "leaf", "with"):
            require(spent == COST[level], row["name"])
        samples.append((level, build, legal))
    require(counts == {True: 240, False: 210}, "coverage")
    print("exports", len(samples), "accepted", counts[True], "rejected", counts[False])
    return samples


def edit_each_node(tree):
    # Exercise every node from both original profiles, including inactive
    # purchases and noncanonical partial ranks. Only consider encodable picks.
    counts = Counter()
    for level, base in tree.base.items():
        for i, node in tree.nodes.items():
            for new in {
                None,
                Pick(),
                Pick(paid=False),
                Pick(0),
                Pick(1),
                Pick(node.ranks),
            }:
                build = base.copy()
                if new is None:
                    build.pop(i, None)
                else:
                    build[i] = new
                if build == base:
                    continue
                require(tree.decode(tree.export(build)) == build, "edit round trip")
                kind = tree.classify(build, level)
                require(
                    (kind == "valid") == (purchase(tree, build, level) is not None),
                    (level, i, new, kind),
                )
                counts[kind] += 1
    require(
        counts["inactive"] and counts["partial_rank"] and counts["valid"],
        "edit coverage",
    )
    print("single node edits", counts.total(), "agreements", counts.total())


def starter_cases(tree):
    # Check mandatory grants without any dependent nodes that could mask
    # their absence. Unspent points are legal at the graph validation layer.
    result = []
    for sel in (0, 1):
        base = {i: Pick(paid=False) for i in [90325, 92538, 94803, 94814]}
        base[SELECTOR] = Pick(choice=sel)
        for omit in [0, *base]:
            build = {i: p for i, p in base.items() if i != omit}
            legal = omit in (0, [94814, 94803][sel])
            require(tree.decode(tree.export(build)) == build, "starter round trip")
            require(
                (tree.classify(build, 81) == "valid")
                == (purchase(tree, build, 81) is not None)
                == legal,
                "starters",
            )
            result.append((81, build, legal))
    print("isolated starter cases", len(result))
    return result


MUTATIONS = {
    "budget_boundary": ("> limit:", ">= limit:"),
    "unlimited": ("> limit:", "> 1000:"),
    "selector_cost": (
        "cost = Counter()",
        "cost = Counter({(3, 0): 1})",
    ),
    "cap": ("if minimum <= level", "if minimum <= 90"),
    "accept_full_partial": (
        "pick.partial < node.cap(level)",
        "pick.partial <= node.cap(level)",
    ),
    "accept_partial_zero": ("0 < pick.partial", "0 <= pick.partial"),
    "skip_grants": ("if node.grant and node.hero in", "if False and node.hero in"),
    "accept_paid_grant": ("if pick.paid == node.grant:", "if False:"),
    "accept_missing_parent": (
        "if node.parents and node.parents.isdisjoint(full):",
        "if False:",
    ),
    "allow_partial_parent": (
        "node.parents.isdisjoint(full)",
        "node.parents.isdisjoint(ranks)",
    ),
    "all_parents": ("node.parents.isdisjoint(full)", "not node.parents <= full"),
    "missing_thunder_clap": ("if node.requires and", "if False and"),
    "include_own_tier": ("gate < node.threshold", "gate <= node.threshold"),
    "gate_boundary": (
        ")\n                < node.threshold",
        ")\n                <= node.threshold",
    ),
    "swap_branches": (
        "self.heroes[build[SELECTOR].choice]",
        "self.heroes[1-build[SELECTOR].choice]",
    ),
}


def mutate(raw, samples):
    src = Path(corpus.__file__).read_text()
    for name, (old, new) in MUTATIONS.items():
        require(src.count(old) == 1, name)
        env = dict(vars(corpus))
        exec(compile(src.replace(old, new), name, "exec"), env)
        mutant = env["Tree"](raw)
        different = sum(
            (mutant.classify(build, level) == "valid") != legal
            for level, build, legal in samples
        )
        print(name, different)
        require(different > 0, name)
    print("killed", len(MUTATIONS), "survived", 0)


if __name__ == "__main__":
    raw = Path(sys.argv[1])
    tree = Tree(raw)
    samples = check_cases(tree)
    edit_each_node(tree)
    mutate(raw, samples + starter_cases(tree))
