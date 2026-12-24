"""Fresh gain estimate for the surviving purchases versus equipped gear."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from math import hypot

from .audit import audit
from .final import verify
from .simc_live import measure


def decision(final):
    baseline = final["baseline"]
    winner = final["winner"]
    base = final["scores"][baseline]
    best = final["scores"][winner]
    ratio = best["dps"] / base["dps"]
    # Independent fresh samples. Approximate simultaneous ratio intervals
    # against the baseline, using the delta method and the final critical value.
    margin = (
        0
        if baseline == winner
        else final["z"] * 100 * hypot(best["se"], ratio * base["se"]) / base["dps"]
    )
    gain = 100 * (ratio - 1)
    return dict(
        chosen=winner if final["resolved"] and gain > margin else baseline,
        delta_pct=gain,
        margin_pp=margin,
    )


def confirm(binary, profile, source, n, seed):
    data = json.loads(source.read_bytes())
    if sha256(profile.read_bytes()).hexdigest() != data["sha256"]:
        raise ValueError("Changed profile")
    screen = data["screen"]
    final = data["final"]
    initial_seed = screen[0]["sample"]["seed"]
    budgets = data["limits"]
    if seed < initial_seed + len(screen) + 6 * len(budgets):
        raise ValueError("Use fresh seeds after the adaptive run")
    audit(final, budgets, initial_seed + len(screen), baseline=0)
    order = sorted(range(len(screen)), key=lambda i: -screen[i]["sample"]["dps"])
    if (
        order[:5] != final["shortlist"]
        or screen[0]["receipt"]["result"]["totalCopper"] != 0
    ):
        raise ValueError("Unexpected finalists or baseline")
    contenders = [i for i in final["remaining"] if i != 0]
    if not contenders:
        raise ValueError("Only equipped gear remains")

    def sample(i, count, trial_seed):
        return measure(
            binary, profile, data["spec"], screen[i]["gear"], count, trial_seed
        )

    fresh = verify(contenders, sample, (n,), seed, baseline=0)
    audit(fresh, (n,), seed, baseline=0)
    result = decision(fresh)
    return dict(
        source_sha256=sha256(source.read_bytes()).hexdigest(),
        n=n,
        seed=seed,
        final=fresh,
        **result,
        receipt=screen[result["chosen"]]["receipt"]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("binary", "profile", "source"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--samples", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    print(
        json.dumps(
            confirm(args.binary, args.profile, args.source, args.samples, args.seed),
            indent=2,
            allow_nan=False,
        )
    )
