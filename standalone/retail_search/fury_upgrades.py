"""Requote all single upgrades on positive Fury hosts before choosing a purchase."""

from pathlib import Path
import sys
import json
from .fury_confirm import run, singletons
from .fury_combinations import attach


def choices(out):
    hosts = {}
    for realm, rows in singletons(out / "fast/rank.jsonl").items():
        for r in rows:
            if r["ratio"] <= 1:
                continue
            yield r
            slot, key, *_ = r["parts"][0]
            hosts[realm, key, slot] = r
    with (out / "enhancements.jsonl").open() as f:
        for q in map(json.loads, f):
            host = hosts.get((q["realm"], q["key"], q["slot"]))
            if host:
                yield attach(host, q)


if __name__ == "__main__":
    root, out = map(lambda s: Path(s).resolve(), sys.argv[1:])
    rows = list(choices(out))
    (out / "upgrades.json").write_text(json.dumps(rows))
    run(
        root,
        out,
        2000,
        6,
        191009,
        commands=[r["commands"] for r in rows],
        filename="enchanted.jsonl",
    )
