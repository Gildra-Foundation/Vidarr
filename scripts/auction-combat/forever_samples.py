"""Generate anonymous PGO training data or time alternating real WoWSims probes."""
import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
import time

CONTROLS = Path(__file__).resolve().parents[1] / "forever-auction/reference/controls.json.gz"


def cases(train):
    with gzip.open(CONTROLS) as f:
        profiles = json.load(f)
    for name, request in profiles.items():
        counts = [500 if name == "warrior-fury" else 200] if train else [32, 68, 100, 650 if name == "warrior-fury" else 48]
        for j, count in enumerate(counts):
            request["simOptions"] = dict(iterations=count, randomSeed=str(8760031 if train else 3241701+j),
                                         useLabeledRands=True)
            yield name, count, json.dumps(request, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def measure(binary, rows, expected=None):
    results = []
    start = time.perf_counter()
    with subprocess.Popen([str(binary.resolve())], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as worker:
        for i, (name, count, body) in enumerate(rows):
            worker.stdin.write(body)
            worker.stdin.flush()
            scores = json.loads(worker.stdout.readline())["scores"]
            if len(scores) != count or not all(math.isfinite(x) for x in scores):
                raise ValueError(f"{name} incomplete results")
            if expected is not None and scores != expected[i]:
                raise ValueError(f"{name} iteration mismatch at request {i}")
            results.append(scores)
        worker.stdin.close()
        if worker.stdout.read() or worker.wait():
            raise ValueError("Unexpected scorer output or exit")
    return time.perf_counter()-start, results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", action="store_true")
    parser.add_argument("--rounds", default=4, type=int)
    parser.add_argument("binaries", type=Path, nargs="*")
    args = parser.parse_args()
    if args.training:
        for _, _, row in cases(True):
            sys.stdout.buffer.write(row)
        return
    if not args.binaries or args.rounds < 1:
        parser.error("Provide the original scorer followed by the builds to compare")
    rows = list(cases(False))
    expected = None
    samples = {str(b): [] for b in args.binaries}
    for r in range(args.rounds):
        for binary in args.binaries[::1 if r % 2 == 0 else -1]:
            seconds, result = measure(binary, rows, expected)
            if expected is None:
                expected = result
            samples[str(binary)].append(round(seconds, 4))
    print(json.dumps(dict(fights=sum(n for _, n, _ in rows), requests=len(rows),
                          digest=hashlib.sha256(json.dumps(expected).encode()).hexdigest(),
                          times=samples, medians={k: statistics.median(v) for k, v in samples.items()})))


if __name__ == "__main__":
    main()
