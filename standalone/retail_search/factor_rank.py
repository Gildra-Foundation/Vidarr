"""Experimental fixed-domain ranking and independent native verification."""

import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from .depth import scenario, SEEDS
from .factors import design, fingerprint
from .final import Sample, verify
from .mixed import evaluate


def inputs(data, report, name):
    if fingerprint(data) != report["design"]:
        raise ValueError("Calibration domain mismatch")
    ref, groups = design(data["rows"])
    required = sorted(set(i for group in groups for i in group))
    if [p["i"] for p in report["probes"]] != required:
        raise ValueError("Incomplete calibration")
    values = {}
    for p in report["probes"]:
        i = p["i"]
        if p["seed"] != SEEDS[name] + 4000000 + i or p["n"] != (
            3000 if i in (0, ref) else 1500
        ):
            raise ValueError("Unexpected calibration stream")
        values[i] = Sample.from_simc(p["n"], p["dps"], p["se"]).dps
    return values[ref], [[values[i] for i in group] for group in groups]


def top(rows, scores):
    if len(scores) != len(rows):
        raise ValueError("Incomplete ranking")
    return sorted(range(1, len(rows)), key=lambda i: (-scores[i], rows[i]["cost"], i))[
        :5
    ]


def run(binary, profiles, model, out, name):
    profile, seed, data = scenario(profiles, name)
    rows = data["rows"]
    report = json.loads((out / f"factors_{name}.json").read_bytes())
    start = perf_counter()
    ref, triples = inputs(data, report, name)
    payload = "\n".join([str(ref), *(" ".join(map(str, t)) for t in triples)])
    scores = list(
        map(
            float,
            subprocess.check_output([model], text=True, input=payload).splitlines(),
        )
    )
    shortlist = top(rows, scores)
    elapsed = perf_counter() - start

    def simulate(i, n, stream):
        return evaluate(binary, profile, data["spec"], rows[i]["gear"], n, stream)[0]

    final = verify(shortlist, simulate, [750, 2000], seed + 5000000, baseline=0)
    report.update(rank_seconds=elapsed, scores=scores, final=final)
    return report


if __name__ == "__main__":
    binary, profiles, model, out = [Path(p).resolve() for p in sys.argv[1:5]]
    for name in sys.argv[5:]:
        report = run(binary, profiles, model, out, name)
        (out / f"rank_{name}.json").write_text(
            json.dumps(report, indent=2, allow_nan=False) + "\n"
        )
        print(
            name,
            report["rank_seconds"],
            report["final"]["shortlist"],
            report["final"]["remaining"],
            flush=True,
        )
