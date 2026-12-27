"""SimC verification and paired reports for M66. Never use native scores in the Rust shortlist."""

import argparse
import json
from pathlib import Path
from .fury_combinations import singletons, order
from .fury_screen import run


def results(path):
    data = {}
    for line in (path / "scores.jsonl").open():
        cmd, dps, base, error = json.loads(line)
        if not dps or not base or tuple(cmd) in data:
            raise ValueError(f"unverified or duplicate job: {cmd}")
        data[tuple(cmd)] = (dps, base, error)
    return data


def native(r, data):
    a, b, _ = data[tuple(r["commands"])]
    return a / b


def shortlist(rows, data):
    return sorted(rows, key=lambda r: (-native(r, data), *order(r)[1:]))[:5]


def verify(root, out, mode, n, seed, workers):
    groups = singletons(
        out / ("fast" if mode == "fast-check" else "rank") / "rank.jsonl"
    )
    if mode in ("hybrid", "fast-check"):
        jobs = [r["commands"] for rows in groups.values() for r in rows[:5]]
    else:
        data = results(out / "screen")
        if set(data) != {(r["commands"][0],) for rows in groups.values() for r in rows}:
            raise ValueError("incomplete reference")
        if mode == "reference":
            jobs = [
                r["commands"] for rows in groups.values() for r in shortlist(rows, data)
            ]
        else:
            extra = json.loads((out / "extra.json").read_bytes())
            data.update(results(out / "extra"))
            for r in extra:
                groups[r["realm"]].append(r)
            jobs = [
                r["commands"] for rows in groups.values() for r in shortlist(rows, data)
            ]
    run(
        root / "m51/simc/engine/simc",
        root / "m52/actors/fury-warrior",
        out / mode,
        jobs,
        n,
        seed,
        workers,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "out"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("mode", choices=["fast-check", "hybrid", "reference", "expanded"])
    p.add_argument("--n", type=int, default=750)
    p.add_argument("--seed", type=int, default=181003)
    p.add_argument("--workers", type=int, default=6)
    verify(**vars(p.parse_args()))
