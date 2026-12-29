"""Generate legal and illegal Fury exports independently of the Rust decoder."""

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[5] / "standalone"
TRAITS = ROOT / "retail-formulas/data/talents.jsonl"
SOURCE = "2fe11e9077bf1cb91c2793924be0f8089312b4cfd346a0308cef08c44afba67a"
EDGES = "6b5694ea9d1e25f34fac1c388c045aa205cc1ab53b33e4cfedde7419bcc0f7d3"
RAW = "8ab323b1864d4931f9f7340de9ba1df0fc0b5e3d527ab0e0a2b38d9b05727c03"
TALENTS = "532010eb52bf36f87dc39b68ed97a97b000647c00f4ddb4092b1030370dd1e8b"
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
LIMITS = {81: (31, 31, 10), 90: (34, 34, 13)}
SELECTOR = 99852
APEX = 110412


def require(ok, label):
    if not ok:
        raise ValueError(label)


def pinned(path, digest):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, path)
    return list(map(json.loads, data.splitlines()))


@dataclass(frozen=True)
class Node:
    tree: int
    hero: int
    grant: bool
    choice: bool
    parents: frozenset
    requires: int
    threshold: int
    ranks: int
    levels: tuple

    def cap(self, level):
        return (
            max((n for minimum, n in self.levels if minimum <= level), default=0)
            if self.levels
            else self.ranks
        )


@dataclass(frozen=True)
class Pick:
    # None encodes the FULL marker. An explicit number is a partial rank.
    partial: int | None = None
    choice: int = 0
    paid: bool = True


def bits(code):
    return "".join(format(ALPHABET.index(c), "06b")[::-1] for c in code)


def encode(n, width):
    require(0 <= n < 1 << width, "bit width")
    return format(n, f"0{width}b")[::-1]


class Tree:
    def __init__(self, path):
        source, *edges = pinned(path, RAW)
        require(
            (source["source"], source["build"], source["tree"])
            == (SOURCE, "12.1.0.69587", 850),
            "wrong source",
        )
        nodes = source["nodes"]
        self.order = sorted(j["id"] for j in nodes)
        require(len(self.order) == len(set(self.order)) == 209, "node order")
        official = {
            (int(f), int(t))
            for digest, f, t, kind in edges
            if digest == EDGES and kind == "2"
        }
        require(
            len(official) == 298
            and official
            == {(f, j["id"]) for j in nodes for f in j["prev"]}
            == {(j["id"], t) for j in nodes for t in j["next"]},
            "graph disagreement",
        )
        by_node = defaultdict(list)
        for t in pinned(TRAITS, TALENTS):
            if t["tree"] in (1, 2, 3, 4) and 72 in t["specs"]:
                by_node[t["node"]].append(t)
        self.nodes = {}
        for j in nodes:
            if 72 not in j.get("visibleFor", [72]):
                continue
            i = j["id"]
            group = by_node[i]
            require([t["entry"] for t in group] == [e["id"] for e in j["entries"]], i)
            t = group[0]
            granted = 72 in j.get("grantedFor", []) or j.get("freeNode", False)
            require(granted == (72 in t["granted"]), i)
            if i == SELECTOR:
                self.heroes = tuple(e["traitSubTreeId"] for e in j["entries"])
                require(self.heroes == tuple(t["hero"] for t in group) == (61, 60), i)
            self.nodes[i] = Node(
                t["tree"],
                j.get("subTreeId", 0),
                granted,
                j["type"] in ("choice", "subtree"),
                frozenset(j["prev"]).intersection(by_node),
                j.get("requiresNode", 0),
                j.get("reqPoints", 0),
                j.get("maxRanks", 1),
                tuple((r["level"], r["maxRanks"]) for r in j.get("rankLevels", [])),
            )
        require(len(self.nodes) == len(by_node) == 107, "Fury node count")
        self.base = {}
        for level, name in [(81, "hero.simc"), (90, "inputs/MID1.simc")]:
            code = next(
                line[8:]
                for line in (ROOT / "fury-poc" / name).read_text().splitlines()
                if line.startswith("talents=")
            )
            head = bits(code)[:152]
            if level == 81:
                self.head = head
                require(
                    head[:24] == encode(2, 8) + encode(72, 16) and "1" in head[24:],
                    "header",
                )
            build = self.decode(code)
            require(
                bits(self.export(build))[152:] == bits(code)[152:], "base round trip"
            )
            self.base[level] = build

    def decode(self, code):
        stream = iter(bits(code)[152:])

        def get(n=1):
            return sum(int(next(stream)) << bit for bit in range(n))

        result = {}
        for i in self.order:
            if get():
                paid = bool(get())
                partial = get(6) if paid and get() else None
                choice = get(2) if paid and get() else 0
                result[i] = Pick(partial, choice, paid)
        require("1" not in stream, "trailing data")
        return result

    def export(self, build):
        raw = self.head
        for i in self.order:
            raw += encode(i in build, 1)
            if i in build:
                pick = build[i]
                raw += encode(pick.paid, 1)
                if pick.paid:
                    raw += (
                        "0" if pick.partial is None else "1" + encode(pick.partial, 6)
                    )
                    raw += "1" + encode(pick.choice, 2) if self.nodes[i].choice else "0"
        return "".join(
            ALPHABET[int(raw[i : i + 6][::-1], 2)] for i in range(0, len(raw), 6)
        )

    def classify(self, build, level):
        if SELECTOR not in build or build[SELECTOR].choice not in (0, 1):
            return "selector"
        hero = self.heroes[build[SELECTOR].choice]
        cost = Counter()
        ranks = {}
        for i, node in self.nodes.items():
            if node.grant and node.hero in (0, hero) and i not in build:
                return "missing_grant"
            if i not in build:
                continue
            pick = build[i]
            if pick.paid == node.grant:
                return "grant_flag"
            if node.hero not in (0, hero):
                if node.grant:
                    continue
                return "inactive"
            if pick.partial is not None and not 0 < pick.partial < node.cap(level):
                return "partial_rank"
            ranks[i] = pick.partial or node.cap(level)
            if not node.grant and i != SELECTOR:
                cost[node.tree, node.threshold] += ranks[i]

        for t, limit in enumerate(LIMITS[level], 1):
            if sum(v for (tree, _), v in cost.items() if tree == t) > limit:
                return f"budget_{t}"
        full = {i for i, n in ranks.items() if n == self.nodes[i].cap(level)}
        for i in sorted(ranks):
            node = self.nodes[i]
            if node.requires and node.requires not in full:
                return "thunder_clap"
            if node.parents and node.parents.isdisjoint(full):
                return (
                    "partial_parent" if not node.parents.isdisjoint(ranks) else "parent"
                )
            if (
                sum(
                    v
                    for (tree, gate), v in cost.items()
                    if tree == node.tree and gate < node.threshold
                )
                < node.threshold
            ):
                return f"gate_{node.tree}_{node.threshold}"
        return "valid"


def variants(tree):
    for level, base in tree.base.items():
        yield f"reference-{level}", level, base
        for i in sorted(base):
            node = tree.nodes[i]
            p = base[i]
            trimmed = base.copy()
            del trimmed[i]
            yield f"remove-{level}-{i}", level, trimmed
            if node.grant or i in (90392, SELECTOR, 90328):
                yield f"grant-{level}-{i}", level, {**base, i: Pick(paid=not p.paid)}
            if node.choice and i != SELECTOR:
                yield f"choice-{level}-{i}", level, {
                    **base,
                    i: Pick(choice=1 - p.choice),
                }
            if node.ranks > 1:
                for rank in range(node.ranks):
                    yield f"rank-{level}-{i}-{rank}", level, {**base, i: Pick(rank)}
            if node.grant or tree.classify(trimmed, level) != "valid":
                continue
            for other, target in sorted(tree.nodes.items()):
                if other in base or (node.tree, node.hero, node.cap(level)) != (
                    target.tree,
                    target.hero,
                    target.cap(level),
                ):
                    continue
                swapped = {**trimmed, other: Pick()}
                if tree.classify(swapped, level) == "valid":
                    yield f"leaf-{level}-{i}-{other}", level, swapped
        for i, node in sorted(tree.nodes.items()):
            if i not in base and node.hero in (0, tree.heroes[base[SELECTOR].choice]):
                yield f"over-{level}-{i}", level, {**base, i: Pick()}

        # Minimal dependency chains. Every edge is satisfied but the total
        # paid below the threshold is too small to unlock the target.
        for i in (90331, 90347, 90397, APEX):
            build = {
                k: p for k, p in base.items() if tree.nodes[k].grant or k == SELECTOR
            }
            cursor = i
            while cursor not in build:
                build[cursor] = Pick()
                parents = tree.nodes[cursor].parents
                if not parents:
                    break
                cursor = min(parents)
            yield f"gate-{level}-{i}", level, build

    # The original Thane has no Thunder Clap. Swap one class point, then
    # move one hero point to Crashing Thunder. Test both sides of the edge.
    thane = tree.base[81]
    for i in (94792, 94805, 94807, 109809):
        build = {k: p for k, p in thane.items() if k != i}
        build[94816] = Pick()
        yield f"no-clap-81-{i}", 81, build
        build = build.copy()
        del build[90347]
        build[90343] = Pick()
        yield f"with-clap-81-{i}", 81, build
        yield f"extra-hero-81-{i}", 81, {**build, i: thane[i]}

    # Keep both unpaid starters. Only one selected branch consumes points.
    for level, other in [(81, 90), (90, 81)]:
        swapped = {i: p for i, p in tree.base[level].items() if tree.nodes[i].tree <= 2}
        swapped.update(
            {i: p for i, p in tree.base[other].items() if tree.nodes[i].tree >= 3}
        )
        if level == 81:
            for i in (109815, 109816, 109817):
                del swapped[i]
        yield f"branch-{level}", level, swapped
        yield f"missing-branch-{level}", level, {
            i: p for i, p in swapped.items() if i != SELECTOR
        }


def cases(tree):
    seen = set()
    for name, level, build in variants(tree):
        code = tree.export(build)
        if (level, code) in seen:
            continue
        seen.add((level, code))
        decoded = tree.decode(code)
        require(build == decoded, name)
        status = tree.classify(decoded, level)
        category = name.split("-")[0] if status == "valid" else status
        yield name, level, int(status == "valid"), code, category


def main(raw, output):
    tree = Tree(raw)
    rows = list(cases(tree))
    with output.open("w") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow("name level legal talents category".split())
        writer.writerows(rows)
    print("tree", len(tree.order), "fury", len(tree.nodes), "caps", LIMITS)
    print("cases", len(rows), "sha256", sha256(output.read_bytes()).hexdigest())
    counts = Counter((category, legal, level) for _, level, legal, _, category in rows)
    print("category legal 81 90")
    for category, legal in sorted({(k, v) for k, v, _ in counts}):
        print(category, legal, *(counts[category, legal, level] for level in LIMITS))


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
