"""Verify the actual retained stats of every distinct M82 enhanced outfit."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from .fury90_gems import SLOTS, pool, quote
from .fury90_gems_probe import probe, verify
from .fury90_screen import changes, check_gear, profile
from .fury_build import Native
from .fury_report import write

EXPECTED = "485b932eb642a5e96a858d9f2f28662b8a11b46094fe9ac73eee9e554ab6f4fd"


def controls(root):
    seen = {}
    data = (root / "m82/reference/offers.jsonl").read_bytes()
    if sha256(data).hexdigest() != EXPECTED:
        raise ValueError("unexpected purchase pool")
    for row in map(json.loads, data.splitlines()):
        if not row["enhancements"]:
            continue
        available = pool(root, row["snapshot"])
        slots = {part[0] for part in row["parts"]}
        choice = quote(
            [available[tuple(part)] for part in row["enhancements"]], slots, row["cost"]
        )
        key = tuple(row["commands"])
        if choice.cost + row["cost"] != row["total"] or not set(choice.commands) <= set(
            key
        ):
            raise ValueError("unexpected joint receipt")
        # Same commands recur on multiple markets at different prices.
        old = seen.setdefault(key, (slots, choice))
        if old[0] != slots or old[1].parts != choice.parts:
            raise ValueError("ambiguous retained upgrades")
    return seen


def run(root, output):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    folder = root / "m82/gems"
    actor = profile()
    base = json.loads((folder / "gear.json").read_bytes())
    selected = controls(root)
    jobs = list(selected)
    counts = Counter()
    for i in range(0, len(jobs), 48):
        page = [SimpleNamespace(commands=cmd) for cmd in jobs[i : i + 48]]
        for job, actual in zip(page, probe(binary, folder, actor, page), strict=True):
            slots, choice = selected[job.commands]
            requested = changes(job.commands, actor[1])
            check_gear(actual, requested, base)
            replaced = {SLOTS[s] for s in slots}
            if set(requested) != replaced | {SLOTS[v.slot] for v in choice.selected}:
                raise ValueError("unexpected host change")
            retained = base.keys() - replaced
            verify(
                {s: base[s] for s in retained}, {s: actual[s] for s in retained}, choice
            )
            n = sum(v.kind == "gem" for v in choice.selected)
            counts[len(replaced), n, len(choice.parts) - n] += 1
    write(
        output,
        [
            dict(
                replaced=changed,
                gems=g,
                enchants=e,
                commands=n,
                retained_items=(16 - changed) * n,
            )
            for (changed, g, e), n in sorted(counts.items())
        ],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("output", type=Path)
    run(**vars(p.parse_args()))
