"""Estimate complete dominated branches while preserving every intermediate leader."""
from collections import defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from equivalence import bench, key, retail

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"forever-auction"))
from neck_equivalence import TABLE


@dataclass
class Row:
    state: object
    branch: object
    cost: int
    scores: list
    display: bool = False
    available: bool = True


def certify(rows):
    # A prior feasible, cheaper receipt has exactly the same samples.
    # Free gains cannot be used as evidence against a paid value leader.
    # An equal price still needs the original receipt tie-break.
    cheapest = {}
    covered = {}
    for i, x in enumerate(rows):
        if x.state is None or x.cost <= 0 or not x.available:
            continue
        j = cheapest.get(x.state)
        if j is None or rows[j].cost > x.cost:
            cheapest[x.state] = i
        elif not x.display and rows[j].cost < x.cost:
            if x.scores != rows[j].scores:
                raise ValueError("invalid state projection")
            covered[i] = j
    return covered


def trial(rows, active):
    covered = certify(rows) if active else {}
    branches = defaultdict(set)
    for i, row in enumerate(rows):
        branches[row.branch].add(i)
    entire = [v for v in branches.values() if len(v)>1 and v <= covered.keys()]
    return [len(rows)-len(covered), 750*(len(rows)-len(covered)), len(entire), sum(map(len, entire))]


def forever_rows(f, ledger):
    # Capture and decision ledger are from a single frozen profile, seed
    # sequence, encounter and binary. Do not mix ledgers across owners.
    controls = json.loads(f.read_bytes().splitlines()[1])
    decisions = json.loads(ledger.read_bytes().splitlines()[1])
    samples = [(g, s) for stage, gears, scores in controls if stage == "equipment"
               for g, s in zip(gears, scores, strict=True) if len(s)==750]
    rows = []
    for (gear, scores), decision in zip(samples[1:], decisions, strict=True):
        if scores != decision[1] or samples[0][1] != decision[0]:
            raise ValueError("misaligned receipts")
        neck = gear[1]
        item, suffix = neck.get("id"), neck.get("randomSuffix")
        if (item, suffix) in TABLE and not neck.get("enchant"):
            gear[1] = dict(neck, id=TABLE[item, suffix])
        rows.append(Row(key(gear), item, decision[3], scores))
    for i in certify(rows):
        if decisions[i][-1] is not None:
            raise ValueError("incumbent changed")
    return rows


def retail_rows(f):
    return [Row(key(r["body"]), r["body"]["gearChanges"][0]["itemId"], r["cost"],
                r["trace"], display=r["slots"] == 1)
            for r in retail(f) if r["slots"] and len(r["trace"]) == 750]


if __name__ == "__main__":
    root, old = map(Path, sys.argv[1:])
    for name, saved in [("cold", "final-quick"), ("quick", "real-quick"), ("full", "real-full")]:
        rows = forever_rows(root/("f-"+name), old/saved)
        bench("f-"+name, lambda active: trial(rows, active))
    for name in ("full", "paid"):
        rows = retail_rows(root/("r-"+name))
        bench("r-"+name, lambda active: trial(rows, active))
