"""One independent follow-up for every screen error over the DPS target.

Do not replace any estimate in the original benchmark. Shared seeds across
Rust rows do not imply pairing with the independent SimC samples.
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from math import hypot, isfinite
from pathlib import Path
from statistics import NormalDist
from time import perf_counter
from plate_search import EQUIPPED, predict, sample

OUTPUT = Path("effect_check.json")
N = 20000
RUST_SEED = 7760000
SIM_SEED = 12100000


def failures(data):
    if (
        list(map(tuple, data["rows"])) != EQUIPPED.rows
        or data["seconds"] != EQUIPPED.seconds
    ):
        raise ValueError("Wrong screen")
    keys = [str(i) for i in range(len(EQUIPPED.rows))]
    a, b = (data[k]["scores"] for k in ("hybrid", "full"))
    if list(a) != keys or list(b) != keys:
        raise ValueError("Incomplete screen")
    return [int(i) for i in keys if abs(100 * (a[i]["dps"] / b[i]["dps"] - 1)) > 0.5]


def models(keys):
    return predict(keys, EQUIPPED, trials=N, seed=RUST_SEED)


def collect(keys, sim):
    start = perf_counter()
    a = models(keys)
    with ThreadPoolExecutor(4) as pool:
        b = list(pool.map(lambda i: sample(sim, i, N, SIM_SEED + i, EQUIPPED), keys))
    return dict(keys=keys, model=a, simc=b, seconds=perf_counter() - start)


def audit(keys, data):
    if data["keys"] != keys or not 0 < data["seconds"] < float("inf"):
        raise ValueError("Sample identity")
    z = NormalDist().inv_cdf(1 - 0.01 / (2 * len(keys)))
    for i, a, b in zip(keys, data["model"], data["simc"], strict=True):
        if (a["seed"], b["seed"], a["n"], b["n"]) != (RUST_SEED, SIM_SEED + i, N, N):
            raise ValueError("Mismatched seed or count")
        for r in (a, b):
            if not (
                isfinite(r["dps"]) and r["dps"] > 0 and 0 <= r["se"] < float("inf")
            ):
                raise ValueError("Invalid sample")
        ratio = a["dps"] / b["dps"]
        err = 100 * (ratio - 1)
        # Delta method for the ratio of independent sample means.
        margin = 100 * z * hypot(a["se"], ratio * b["se"]) / b["dps"]
        print(i, err, err - margin, err + margin)
    print("seconds", data["seconds"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--simc")
    args = parser.parse_args()
    ids = failures(json.loads(EQUIPPED.output.read_text()))
    if not ids:
        print("No errors over 0.5%")
    elif args.simc:
        run = collect(ids, args.simc)
        audit(ids, run)
        OUTPUT.write_text(json.dumps(run, indent=2, allow_nan=False) + "\n")
    else:
        run = json.loads(OUTPUT.read_text())
        if run["model"] != models(ids):
            raise ValueError("Model changed")
        audit(ids, run)
