"""Only count exact ranks observed in successful end-to-end Rust scores."""

import csv
import json
import math
from collections import defaultdict
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "path-coverage"))
import audit


def inputs():
    order = set()
    nodes = defaultdict(list)
    catalog = {}
    for t in map(json.loads, audit.TRAITS.read_text().splitlines()):
        if t["tree"] not in (1, 2, 3, 4) or {71, 72, 73}.isdisjoint(t["specs"]):
            continue
        order.add(t["node"])
        if 72 in t["specs"]:
            nodes[t["node"]].append(t)
            catalog[t["entry"]] = t
    return sorted(order), nodes, catalog


def scores(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def verify(before, after):
    order, nodes, catalog = inputs()
    cases = {}
    for folder in ["graph-cases", "rank-paths"]:
        for row in scores(HERE.parent / folder / "cases.tsv"):
            if row["legal"] != "1":
                continue
            key = row["name"]
            level = int(row["level"])
            hero, active = audit.decode(row["talents"], level, order, nodes)
            for actor in (["Elkardia"] if level == 81 else ["Mid1", "Mid2"]):
                if (actor, key) in cases:
                    raise ValueError("duplicate export")
                cases[actor, key] = (hero, active, folder)
    if len(cases) != 399:
        raise ValueError("case inventory")
    found = defaultdict(list)
    for folder, series in [("graph-cases", before), ("rank-paths", after)]:
        for row in series:
            if row.get("stage", "scored") != "scored":
                continue
            control, key = row["control"], row["case"]
            hero, active, source = cases.pop((control, key))
            if source != folder:
                raise ValueError(key)
            if source == "rank-paths":
                branch, entry, rank = key.split("-")
                if (
                    (int(row["seed"]), int(row["groups"])) != (733201, 256)
                    or hero != branch
                    or active.get(int(entry)) != int(rank)
                ):
                    raise ValueError("wrong target")
            elif row["branch_or_reason"] != hero or row["groups"] != "4":
                raise ValueError("wrong control")
            for field in ("dps", "se"):
                if not 0 < float(row[field]) < math.inf:
                    raise ValueError(field)
            for entry, rank in active.items():
                t = catalog[entry]
                if t["hero"] and audit.BRANCH[t["hero"]] != hero:
                    if 72 not in t["granted"]:
                        raise ValueError("inactive")
                    continue
                if t["tree"] != 4:
                    found[hero, entry, rank].append((source, control, key))
    expected = {
        (hero, i, r)
        for i, t in catalog.items()
        if t["tree"] != 4
        for hero in audit.BRANCH.values()
        if not t["hero"] or hero == audit.BRANCH[t["hero"]]
        for r in range(1, t["ranks"] + 1)
    }
    if cases or len(expected) != 229 or expected != found.keys():
        raise ValueError("coverage")
    return found


def main():
    before = scores(HERE.parent / "path-scores/scores.tsv")
    after = scores(HERE / "scores.tsv")
    found = verify(before, after)
    for modified in (
        after[:-1],
        after + [after[0]],
        [{**after[0], "groups": "1"}, *after[1:]],
        [{**after[0], "dps": "nan"}, *after[1:]],
    ):
        try:
            verify(before, modified)
        except (KeyError, ValueError):
            continue
        raise RuntimeError("invalid input accepted")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("branch entry rank previous added control example".split())
    for key, rows in sorted(found.items()):
        n = sum(source == "graph-cases" for source, _, _ in rows)
        writer.writerow([*key, n, len(rows) - n, *rows[0][1:]])


if __name__ == "__main__":
    main()
