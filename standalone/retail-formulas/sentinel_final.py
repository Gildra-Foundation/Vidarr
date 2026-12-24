"""Re-run the same archived shortlists and seeds with two additional planned looks."""

import json
from pathlib import Path
import sys
import marks_search as m
from retail_search.final import verify
from retail_search.audit import audit

BUILDS = ("critical", "rapid", "take_aim")
OUTPUT = Path("sentinel_extended.json")


def run(sim, build, baseline):
    rows = m.grid(build)
    sample = m.sampler(sim, build, rows, baseline["bows"])
    return verify(
        baseline["final"]["shortlist"],
        sample,
        m.EXTENDED,
        m.seed_for("hybrid", build) + len(rows),
        split=True,
    )


def report(build, baseline, new):
    old = baseline["final"]
    if old["shortlist"] != new["shortlist"]:
        raise ValueError("Shortlist mismatch")
    audit(new, m.EXTENDED, m.seed_for("hybrid", build) + len(m.grid(build)), split=True)

    # A different threshold can change eliminations, so compare only matching jobs.
    def batches(final):
        return {
            (b["key"], b["seed"], b["n"]): b
            for r in final["rounds"]
            for b in r["batches"]
        }

    first, second = batches(old), batches(new)
    common = first.keys() & second.keys()
    if len(common) < 5 or any(first[k] != second[k] for k in common):
        raise ValueError("Mismatched paired simulations")
    tie = json.loads(m.path("ties", build).read_text())
    old_seconds = old["seconds"] + tie["seconds"]
    old_fights = old["fights"] + sum(x[8] for x in tie["rows"].values())
    print(
        build,
        "paired jobs",
        len(common),
        "previous",
        old_seconds,
        old_fights,
        "extended",
        new["seconds"],
        new["fights"],
        "remaining",
        new["remaining"],
        "ratio",
        old_seconds / new["seconds"],
        flush=True,
    )


if __name__ == "__main__":
    baseline = {b: m.replay("hybrid", b) for b in BUILDS}
    if len(sys.argv) > 1:
        results = {b: run(sys.argv[1], b, baseline[b]) for b in BUILDS}
        OUTPUT.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
    recorded = json.loads(OUTPUT.read_text())
    for b in BUILDS:
        report(b, baseline[b], recorded[b])
