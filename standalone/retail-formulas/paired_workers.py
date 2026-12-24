"""Measure scheduler changes with identical candidates, SimC seeds and decisions."""

import json
from math import isfinite
from pathlib import Path
from statistics import mean
import sys
import mixed_search as x

BUILD = "volley"
ORDER = (4, 5, 8, 8, 5, 4)
OUTPUT = Path("paired_workers.json")


def signature(document):
    # This includes the raw block samples, all comparisons and the process plan.
    # Duration is the only permitted difference.
    final = dict(document["final"])
    seconds = final.pop("seconds")
    if not isfinite(seconds) or seconds <= 0:
        raise ValueError("Invalid elapsed time")
    # Persisted numeric candidate keys are JSON strings. Normalize before sorting.
    final["scores"] = {str(k): v for k, v in final["scores"].items()}
    return json.dumps(
        dict(final=final, processes=document["processes"]),
        sort_keys=True,
        allow_nan=False,
    )


def measure(sim, screen, expected, workers):
    keys = screen["shortlist"]
    adapter = x.ByHaste(
        sim, BUILD, screen["grid"], screen["bows"], keys, x.LOOKS[-1] // x.BLOCK
    )
    first = x.seed(BUILD, "model") + len(screen["grid"])
    final = x.paired.verify(keys, adapter, x.LOOKS, first, x.BLOCK, workers=workers)
    if signature(dict(final=final, processes=adapter.jobs)) != expected:
        raise ValueError("Changed samples, decisions or process plan")
    print(workers, final["seconds"], flush=True)
    return final["seconds"]


def main(sim=None):
    screen = x.finish(BUILD, "model")
    if len({screen["grid"][k][2] for k in screen["shortlist"]}) != 1:
        raise ValueError("Requires one haste group")
    original = json.loads(x.path(BUILD, "model", "final").read_text())
    expected = signature(original)
    meta = dict(
        build=BUILD,
        order=list(ORDER),
        keys=screen["shortlist"],
        fights=screen["final"]["fights"],
        jobs=sum(len(r["keys"]) for r in original["processes"]),
    )
    if sim:
        seconds = [measure(sim, screen, expected, n) for n in ORDER]
        OUTPUT.write_text(
            json.dumps(dict(meta=meta, seconds=seconds), indent=2, allow_nan=False)
            + "\n"
        )
    data = json.loads(OUTPUT.read_text())
    if (
        data["meta"] != meta
        or len(data["seconds"]) != len(ORDER)
        or not all(isfinite(t) and t > 0 for t in data["seconds"])
    ):
        raise ValueError("Invalid measurement")
    for n in sorted(set(ORDER)):
        values = [t for k, t in zip(ORDER, data["seconds"], strict=True) if k == n]
        print(n, values, mean(values))


if __name__ == "__main__":
    main(*sys.argv[1:])
