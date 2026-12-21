"""Offline dependency limits. Unproved profiles never authorize live reuse."""
import collections
import re
import json
from pathlib import Path
import sys
from equivalence import actor, bench, forever, key, retail, states


def closure(graph, roots):
    visited = set()
    queue = list(roots)
    while queue:
        node = queue.pop()
        if node not in graph:
            return None
        if node not in visited:
            queue.extend(graph[node])
            visited.add(node)
    return visited


def inactive(kind, static):
    # Only the Druid form dependency converts FeralAttackPower. Even that
    # conclusion requires a closed world for dynamic stat readers.
    if not static or kind not in ("ClassWarrior", "ClassMage", "ClassPriest"):
        return set()
    return {16}


def dependencies(root, role):
    """Over-approximate named dependencies. Unresolved expressions need manual review."""
    names = {name: int(i) for name, i in re.findall(
        r"^\s*Stat(\w+) = (\d+);", (root/"proto/common.proto").read_text(), re.M)}
    if names.get("FeralAttackPower") != 16:
        raise ValueError("unrecognized stat layout")
    edges = collections.defaultdict(set)
    readers = set()
    for folder in ("core", "common", role):
        for file in (root/"sim"/folder).rglob("*.go"):
            if file.name.endswith(("_test.go", ".pb.go")):
                continue
            text = file.read_text()
            for src, dst in re.findall(
                    r"(?:AddStatDependency|NewDynamicStatDependency)\(stats\.(\w+),\s*stats\.(\w+)", text):
                edges[dst].add(src)
            if "stats.FeralAttackPower" in text:
                readers.add(file.name)
    graph = {name: edges[name] for name in set(names) | set(edges) | set().union(*edges.values())}
    return names, graph, readers


def kept(root, role, observed):
    names, graph, readers = dependencies(root, role)
    active = closure(graph, [name for name, i in names.items() if i in observed])
    if active is None:
        return set(range(39))
    if readers:
        active.add("FeralAttackPower")
    return observed | {names[n] for n in active if n in names}


def drop(values, axes):
    if any(not isinstance(i, int) or i < 0 or i >= len(values) for i in axes):
        raise ValueError("unknown field")
    return tuple(0 if i in axes else x for i, x in enumerate(values))


def count(groups):
    matches = fights = conflicts = 0
    for series in groups.values():
        for other in series[1:]:
            matches += 1
            fights += len(other)
            conflicts += int(other != series[0])
    return matches, fights, conflicts


def neck(rows, metadata, axes):
    # Deliberately relax item identity to quantify the cost of *also*
    # ignoring stat readers. Equality here is insufficient for certification.
    groups = collections.defaultdict(list)
    for m in metadata:
        x = rows[int(m["key"])]
        c, = x["body"]["gearChanges"]
        if c["itemId"] != m["itemId"] or len(m["appliedStatsV1"]) != 46:
            raise ValueError("metadata")
        if not m.get("nativeNoItemEffects") or m.get("setId"):
            continue
        if m["enhancements"].get("socketCount") != 0:
            continue
        group = (c["slot"], m["itemLevel"], drop(m["appliedStatsV1"], axes))
        groups[group].append(x["trace"])
    return count(groups)


def equipment(rows, projections, axes):
    groups = collections.defaultdict(list)
    for (stage, req, scores), (items, values) in zip(rows, projections, strict=True):
        if stage != "simulate":
            continue
        equipment = actor(req)["equipment"]
        old = equipment["items"]
        try:
            equipment["items"] = (items, drop(values, axes))
            groups[key(req)].append(scores)
        finally:
            equipment["items"] = old
    return count(groups)


def observations(records, name):
    base = {(t, s): v for n, t, s, i, v in records if n == name and i < 0}
    if len(base) != 6 or sum(n == name for n, *_ in records) != 240:
        raise ValueError("grid")
    return {i for n, t, s, i, v in records if n == name and v != base[t, s]}


def main(root, source):
    probes = json.loads((root/"probes").read_bytes())
    for name in ("warrior-fury", "mage-fire", "priest-shadow"):
        print(name, sorted(observations(probes, name)))
    speculative = set(range(39))-observations(probes, "warrior-fury")
    observed = observations(probes, "warrior-fury")
    static = 16 not in kept(source, "warrior", observed)
    if 16 not in kept(source, "druid", observed):
        raise ValueError("form conversion missed")
    print("extra named dependencies", sorted(kept(source, "warrior", observed)-observed))
    for mode in ("full", "paid"):
        rows = retail(root/("r-"+mode))
        meta = json.loads((root/("meta-"+mode)).read_bytes())["variants"]
        # Spirit and AGI_INT convert to none on this warrior. AGI and INT
        # are a separate speculative negative control.
        for axes in ({4, 5}, {1, 3, 4, 5}):
            bench("retail "+mode+str(sorted(axes)), lambda active: neck(rows, meta, axes if active else set()))
    for mode in ("cold", "quick", "full"):
        file = root/("f-"+mode)
        rows = forever(file)
        projection = states(file, rows, False)
        for label, axes in (("forms", inactive("ClassWarrior", static)), ("empirical", speculative)):
            bench(mode+label, lambda active: equipment(rows, projection, axes if active else set()))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
