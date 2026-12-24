"""Check whether distinct purchases tied at the cutoff differ under paired seeds."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from .depth import scenario
from .mixed import evaluate
from .factors import fingerprint
from .factor_rank import top


def boundary(rows, scores):
    cutoff = scores[top(rows, scores)[-1]]
    return [i for i in range(1, len(rows)) if scores[i] == cutoff]


def run(binary, profiles, out):
    profile, seed, data = scenario(profiles, "fury")
    report = json.loads((out / "rank_fury.json").read_bytes())
    if report["design"] != fingerprint(data):
        raise ValueError("Unexpected calibration")
    rows = data["rows"]
    keys = boundary(rows, report["scores"])

    def simulate(job):
        i, offset = job
        score, _ = evaluate(
            binary,
            profile,
            data["spec"],
            rows[i]["gear"],
            2000,
            seed + 7000000 + offset,
        )
        return dict(i=i, **score)

    with ThreadPoolExecutor(4) as pool:
        samples = list(pool.map(simulate, [(i, j) for j in range(2) for i in keys]))
    return dict(design=report["design"], samples=samples)


if __name__ == "__main__":
    binary, profiles, out = [Path(p).resolve() for p in sys.argv[1:4]]
    result = run(binary, profiles, out)
    (out / "boundary_fury.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(result)
