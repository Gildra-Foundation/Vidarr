"""Locate losses of independently measured SimC leaders in a saved joint funnel."""

import argparse
import json
from pathlib import Path

from .fury90_joint_audit import read, relative
from .fury90_picker import SCREEN_SEED, FINAL_SEED
from .fury_report import write


def ordered(plans, values):
    return sorted(plans, key=lambda k: (-values[k], plans[k], k))


def decisions(path):
    groups = {}
    for v in map(json.loads, (path / "choices.jsonl").read_bytes().splitlines()):
        scope = v["snapshot"], v["realm"]
        if v["rank"]:
            groups.setdefault(scope, {})[tuple(v["commands"])] = v["total"]
    if len(groups) != 12 or any(len(v) != 5 for v in groups.values()):
        raise ValueError("incomplete finalist list")
    return groups


def stage(folder, n):
    native = folder / "fallback/scores.jsonl"
    rust = read(folder / "rust.jsonl", n, None)
    other = read(native, max(20, n), SCREEN_SEED) if native.exists() else {}
    if (rust.keys() & other.keys()) - {()}:
        raise ValueError("dual route")
    return relative(other, rust)


def trace(root, union, name):
    folder = root / name / "picker"
    ref = decisions(root / "m90-reference/picker")
    shortlist = decisions(folder)
    first = stage(folder / "first", 10) | stage(folder / "joint", 10)
    second = stage(folder / "second", 200)
    final = read(folder / "final/scores.jsonl", 750, FINAL_SEED)
    native = read(union / "long/scores.jsonl", 2000, 811937)
    offers = {}
    for file in ("offers.jsonl", "additional.jsonl"):
        for r in map(json.loads, (folder / file).read_bytes().splitlines()):
            plans = offers.setdefault((r["snapshot"], r["realm"]), {})
            k = tuple(r["commands"])
            if k in plans:
                raise ValueError("duplicate receipt")
            plans[k] = r["total"]
    for s, plans in offers.items():
        pool = ref[s] | shortlist[s]
        if any(plans[k] != price for k, price in pool.items()):
            raise ValueError("price or eligibility changed")
        best = min(
            [(), *pool], key=lambda k: (-native[k]["dps"], pool[k] if k else 0, k)
        )
        if not best:
            raise ValueError("the equipped control leads, no purchased leader to trace")
        early = ordered(plans, first)
        refined = ordered({k: plans[k] for k in early[:16]}, second)
        if set(refined[:5]) != shortlist[s].keys():
            raise ValueError("unreproducible refinement")

        def position(keys):
            return keys.index(best) + 1 if best in keys else ""

        chosen = sorted(
            [(), *refined[:5]],
            key=lambda k: (-final[k]["dps"], plans[k] if k else 0, k),
        )
        delta = native[best]["dps"] - native[chosen[0]]["dps"]
        yield dict(
            snapshot=s[0],
            realm=s[1],
            initial_rank=position(early),
            refined_rank=position(refined),
            confirmed_rank=position(chosen),
            first_pp=100 * (first[best] - 1),
            cutoff16_pp=100 * (first[early[15]] - 1),
            refined_pp=100 * (second[best] - 1) if best in refined else "",
            cutoff5_pp=100 * (second[refined[4]] - 1),
            long_dps=native[best]["dps"],
            long_se=native[best]["se"],
            long_chosen_dps=native[chosen[0]]["dps"],
            long_chosen_se=native[chosen[0]]["se"],
            loss_dps=delta,
            commands=json.dumps(best, separators=(",", ":")),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "union", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--name", default="m90-hybrid")
    opts = p.parse_args()
    write(opts.out, list(trace(opts.root, opts.union, opts.name)))
