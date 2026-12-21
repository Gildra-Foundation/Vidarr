"""Compare exactly five pairs, requiring identical results across all ten runs."""
import argparse
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
from statistics import median
import tempfile

import forever_samples
import simc_samples


def grid():
    return itertools.product(("warrior-fury", "mage-fire"), range(3241701, 3241704), (1, 3))


def forever_cases():
    with gzip.open(forever_samples.CONTROLS) as f:
        profiles = json.load(f)
    for spec, seed, targets in grid():
        req = profiles[spec]
        encounter = req["encounter"]
        encounter["targets"] = encounter["targets"][:1] * targets
        req["simOptions"] = dict(iterations=100, randomSeed=str(seed), useLabeledRands=True)
        yield spec, 100, json.dumps(req, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def retail(binary, profiles, lean, capture):
    elapsed = 0
    results = []
    for spec, seed, targets in grid():
        with tempfile.TemporaryDirectory() as work:
            metrics, samples, times = simc_samples.native_run(
                binary, profiles[spec], 100, capture, lean, work, seed=seed, targets=targets)
        results.append((metrics, samples))
        elapsed += times[0]
    return elapsed, results


def summary(base, trial):
    if len(base) != 5 or len(trial) != 5 or not all(math.isfinite(x) and x > 0 for x in base + trial):
        raise ValueError("Expected five valid paired durations")
    wins = sum(b < a for a, b in zip(base, trial))
    a, b = median(base), median(trial)
    return dict(seconds=[base, trial], medians=[a, b], ranges=[[min(x), max(x)] for x in (base, trial)],
                improvement_pct=100*(a-b)/a, wins=wins, passed=wins >= 4 and b <= 0.95*a)


def compare(run, base, trial):
    clocks = [[], []]
    expected = None
    for i in range(5):
        for j in (i % 2, 1 - i % 2):
            elapsed, results = run((base, trial)[j])
            digest = hashlib.sha256(json.dumps(results, sort_keys=True, allow_nan=False).encode()).hexdigest()
            if expected is not None and digest != expected:
                raise ValueError(f"Result mismatch at pair {i+1}, build {j}")
            expected = digest
            clocks[j].append(elapsed)
    return dict(signature=expected, **summary(*clocks))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--retail", nargs=2, type=Path, metavar=("FURY", "FIRE"))
    parser.add_argument("--lean", action="store_true")
    parser.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    if args.retail:
        profiles = dict(zip(("warrior-fury", "mage-fire"), args.retail))

        def run(binary):
            return retail(binary, profiles, args.lean, args.capture)
    else:
        if args.capture or args.lean:
            parser.error("Capture and lean flags require Retail profiles")
        cases = list(forever_cases())

        def run(binary):
            return forever_samples.measure(binary, cases)

    print(json.dumps(compare(run, args.base, args.trial)))


if __name__ == "__main__":
    main()
