"""Offline predictions from a prepared cache. No references are read."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, subprocess, sys
from offline import load, resolve, arguments
from sweep import grid


def predict(pair):
    i, (name, data) = pair
    n = (
        20000
        if "-base-base" in name
        or name in ("MID2-base-249671_344", "MID2-base-251117_344")
        else 2500
    )
    seed = 3201000 + i
    args = arguments(resolve(cache, data))

    def run(binary):
        lines = subprocess.check_output(
            [binary, str(n), str(seed), *args], text=True
        ).splitlines()
        result = lines[-1].split()
        if result[0] != "DPS" or result[2] != "CI95":
            raise ValueError(name)
        return dict(dps=float(result[1]), se=float(result[3]) / 1.96)

    result = dict(**run(current), seed=seed, n=n)
    if name.startswith("MID2-"):
        result["before"] = run(previous)
    print(name, flush=True)
    return name, result


if __name__ == "__main__":
    path, current, previous = sys.argv[1:]
    cache = load(Path(path))
    with ThreadPoolExecutor(4) as pool:
        results = dict(pool.map(predict, enumerate(grid())))
    Path("sweep_rust.json").write_text(json.dumps(results, indent=2) + "\n")
