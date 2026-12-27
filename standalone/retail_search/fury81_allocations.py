"""Resolve auction items on the original level-81 Thane, without an answer cache."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from .fury_allocations import allocation_rows, decode
from .fury81_probe import batch, changes, profile
from .fury90_fast import merge
from .fury_build import Native


def encoded_item(change, late):
    """Match M70's displayed receipt. Never use this to generate combat input."""
    fields = ["gildra_candidate", f"id={change['itemId']}"]
    if change["bonusIds"]:
        ordered = sorted(change["bonusIds"], key=lambda n: (n in late, n))
        fields.append("bonus_id=" + "/".join(map(str, ordered)))
    fields.append("source=local")
    mods = {m["type"]: m["value"] for m in change["modifiers"]}
    if 9 in mods:
        fields.append(f"drop_level={mods[9]}")
    if 29 in mods or 30 in mods:
        fields.append(
            "crafted_stats=" + "/".join(str(mods[t]) for t in (29, 30) if t in mods)
        )
    if 28 in mods:
        fields.append(f"content_tuning={mods[28]}")
    return ",".join(fields)


def resolve(root, variants, exe):
    rows = allocation_rows(root, exe, variants, "thane", 81)
    # The same verified level table drives the native bonus ordering.
    with (root / "m54/levels3.db").open() as f:
        late = {
            int(v[1])
            for line in f
            if line.startswith("b ") and (v := line.split())[2] in {"52", "53"}
        }
    items = []
    for i, (line, change) in enumerate(zip(rows, variants, strict=True)):
        item = decode(line, i, change, "thane")
        if change["slot"].startswith("trinket"):
            # These slots rely on native item names, including effect-free hosts.
            item = None
        if item is not None:
            item.update(
                name="gildra_candidate", encoded_item=encoded_item(change, late)
            )
        items.append(item)
    return rows, items


def fallback(binary, requests):
    template = profile().split("\n", 1)[1]
    for i in range(0, len(requests), 64):
        yield from batch(binary, template, requests[i : i + 64])


def probe(root: Path, folder: Path, exe: Path):
    # Input is the original auction intake alone. Keep the command transcript
    # for offline verification, outside the resolver's input path.
    start = perf_counter()
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    variants = changes(folder / "raw.jsonl")
    rows, items = resolve(root, variants, exe)
    missing = [c for c, v in zip(variants, items, strict=True) if v is None]
    ready = perf_counter()
    with (folder / "allocations.txt").open("x") as f:
        f.writelines(row + "\n" for row in rows)
    with (folder / "metadata.jsonl").open("x") as f:
        for record in merge(variants, items, fallback(binary, missing)):
            print(json.dumps(record, separators=(",", ":")), file=f)
    end = perf_counter()
    print(
        dict(
            static=len(variants) - len(missing),
            native=len(missing),
            static_s=ready - start,
            full_s=end - start,
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "folder", "exe"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    probe(**vars(p.parse_args()))
