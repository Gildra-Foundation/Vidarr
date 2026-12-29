"""Audit whether the pinned independent item-level check can be shared."""

from collections import defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path


def contents(path, expected):
    raw = gzip.decompress(Path(path).read_bytes())
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"unverified {path}")
    return raw


def classify(keys, curves, operations):
    def uses_actor(bonus, path=()):
        if bonus in path or len(path) >= 16 or bonus not in operations:
            raise ValueError(f"unresolved bonus dependency {path} -> {bonus}")
        sensitive = False
        for kind, arg in operations[bonus]:
            if kind == 50:
                sensitive |= uses_actor(arg, (*path, bonus))
            elif kind == 11:
                sensitive = True
            elif not 0 <= kind <= 53:
                raise ValueError(f"unknown operation {kind}")
        return sensitive

    result = [0] * 4
    for item, _, bonuses, _, _ in keys:
        flag = int(curves[item] != 0)
        for bonus in bonuses:
            flag |= 2 * uses_actor(bonus)
        result[flag] += 1
    return result


def guards():
    # A template, a direct player-level bonus and the same bonus through
    # a chain must be caught even if their curves happen to be flat.
    curves = {1: 0, 2: 100}
    rules = {10: [(13, 0)], 11: [(11, 0)], 12: [(50, 11)], 13: [(50, 12)]}
    keys = [(i, 0, [b], [], 1) for i in curves for b in rules]
    if classify(keys, curves, rules) != [1, 1, 3, 3]:
        raise ValueError("missed a sensitive key")
    for operation in ((50, 404), (50, 12), (54, 0)):
        try:
            classify(keys, curves, {**rules, 11: [operation]})
        except ValueError:
            continue
        raise ValueError(f"accepted invalid dependency {operation}")


def main():
    guards()
    raw = contents(
        "data/levels3.db.gz",
        "628fdaf71f827f141767a1c7dea220cce225b0cbbff975891a138caa4adb99e0",
    )
    table = contents(
        "data/levels.json.gz",
        "439f2d4ea90be88e4a512c8e381ee124c3cc180dba57e2d247c9bf92e559f687",
    )
    pin, keys = json.loads(table)
    if sha256(Path("captures.json").read_bytes()).hexdigest() != pin:
        raise ValueError("unverified captures")
    curves = {}
    operations = defaultdict(list)
    for line in raw.decode().splitlines():
        match line.split():
            case ["i", item, _, curve, *_]:
                curves[int(item)] = int(curve)
            case ["b", bonus, kind, arg, *_]:
                operations[int(bonus)].append((int(kind), int(arg)))
    totals = classify(keys, curves, operations)
    print("player level dependencies")
    for name, count in zip(("none", "template", "bonus", "both"), totals, strict=True):
        print(name, count)
    if totals != [31781, 0, 0, 0]:
        raise ValueError("shared item-level evidence is invalid for this market")


if __name__ == "__main__":
    main()
