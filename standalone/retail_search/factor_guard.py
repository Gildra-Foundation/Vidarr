"""Audit transfer to retained hunter rings using the paired equivalence fixture."""

from concurrent.futures import ThreadPoolExecutor
from math import hypot
from pathlib import Path
import json
import sys
from time import perf_counter
from .depth import scenario
from .factors import axes, fingerprint, design
from .factor_rank import top
from .mixed import evaluate, WORKERS


def groups(rows):
    groups = {}
    for i, row in enumerate(rows):
        layout, gems, enchants = axes(row)
        if layout is None:
            key = tuple(sorted(gems)), tuple(sorted(enchants))
            groups.setdefault(key, []).append(i)
    return list(groups.values())


def discrepancy(report, check, indices):
    # Propagate independent probe standard errors in the multiplicative model.
    probes = {p["i"]: p for p in report["probes"]}
    ref, terms = indices
    layout, gems, enchant = terms[check["i"]]
    if enchant != ref or gems == ref or layout == ref:
        raise ValueError("Expected a single gem-axis control")
    relative = sum(
        (probes[i]["se"] / probes[i]["dps"]) ** 2 for i in [layout, gems, ref]
    )
    pred = report["scores"][check["i"]]
    return abs(check["dps"] - pred) > max(
        pred * 0.005, 3 * hypot(check["se"], pred * relative**0.5)
    )


def guard(binary, profiles, out):
    profile, seed, data = scenario(profiles, "hunter")
    report = json.loads((out / "rank_hunter.json").read_bytes())
    if report["design"] != fingerprint(data):
        raise ValueError("Unexpected calibration")
    rows = data["rows"]
    indices = design(rows)
    retained = groups(rows)
    checks = [g[0] for g in retained if g[0] and indices[1][g[0]][2] == indices[0]]

    def simulate(i):
        score, _ = evaluate(
            binary, profile, data["spec"], rows[i]["gear"], 750, seed + 6000000 + i
        )
        return dict(i=i, **score)

    start = perf_counter()
    with ThreadPoolExecutor(WORKERS) as pool:
        samples = list(pool.map(simulate, checks))
        failed = [s["i"] for s in samples if discrepancy(report, s, indices)]
        if failed:
            samples.extend(
                pool.map(
                    simulate, [g[0] for g in retained if g[0] and g[0] not in checks]
                )
            )
    return dict(
        design=report["design"],
        seconds=perf_counter() - start,
        failed=failed,
        samples=samples,
    )


def corrected(rows, report, audit):
    if audit["design"] != report["design"]:
        raise ValueError("Guard domain mismatch")
    scores = report["scores"].copy()
    if audit["failed"]:
        values = {s["i"]: s["dps"] for s in audit["samples"]}
        for group in groups(rows):
            if group[0]:
                for i in group:
                    scores[i] = values[group[0]]
    if top(rows, scores) != report["final"]["shortlist"]:
        raise ValueError("Changed shortlist needs fresh native confirmation")
    return scores


if __name__ == "__main__":
    binary, profiles, out = [Path(p).resolve() for p in sys.argv[1:4]]
    audit = guard(binary, profiles, out)
    (out / "guard_hunter.json").write_text(
        json.dumps(audit, indent=2, allow_nan=False) + "\n"
    )
    print(audit["failed"], len(audit["samples"]), audit["seconds"])
