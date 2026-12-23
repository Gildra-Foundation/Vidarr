"""Fixed-budget ranking check. Rust sees only input ratings."""

from concurrent.futures import ThreadPoolExecutor
from itertools import permutations
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

ROWS = list(permutations((100, 200, 400, 600)))
NAMES = ("crit", "haste", "mastery", "versatility")
WORKERS = 4


def rust(workers, rows=ROWS):
    data = "".join(" ".join(map(str, row)) + "\n" for row in rows)
    result = subprocess.check_output(
        ["target/release/examples/rating_search", str(workers)], input=data, text=True
    )
    return dict(enumerate(map(float, result.splitlines())))


def simc(sim, i, final):
    seed = (96100 if final else 94200) + i
    fights = 10000 if final else 3000
    return sample(sim, ROWS[i], fights, seed)


def sample(sim, ratings, fights, seed):
    args = [f"gear_{key}_rating={v}" for key, v in zip(NAMES, ratings, strict=True)]
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "result.json"
        subprocess.run(
            [
                sim,
                "tests/probe.simc",
                "debug=0",
                "max_time=210",
                f"iterations={fights+1}",
                f"seed={seed}",
                *args,
                f"json2={path}",
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        report = json.loads(path.read_text())
        if (
            report["git_revision"] != "18428cd"
            or report["sim"]["options"]["seed"] != seed
        ):
            raise ValueError("Unexpected SimC revision or seed")
        p = report["sim"]["players"][0]
        d = p["collected_data"]["dps"]
        if d["count"] != fights:
            raise ValueError(d["count"])
        return d["mean"], d["mean_std_dev"]


def top(scores):
    return sorted(scores, key=lambda i: (-scores[i], i))[:5]


def main(sim):
    banner = subprocess.check_output([sim, "spell_query=spell.id=1719@90"], text=True)
    if "12.1.0.69587 Live" not in banner or "18428cd" not in banner:
        raise ValueError("Wrong SimC build")
    serial = rust(1)
    start = perf_counter()
    predicted = rust(WORKERS)
    shortlist = top(predicted)
    elapsed = perf_counter() - start
    if serial != predicted or len(predicted) != len(ROWS):
        raise ValueError("Inconsistent Rust batch")
    print("Rust", shortlist, elapsed, flush=True)

    def run(ids, final):
        start = perf_counter()
        with ThreadPoolExecutor(WORKERS) as pool:
            result = dict(
                zip(ids, pool.map(lambda i: simc(sim, i, final), ids), strict=True)
            )
        print(
            "final" if final else "full screen",
            top({i: v[0] for i, v in result.items()}),
            perf_counter() - start,
            flush=True,
        )
        return result

    hybrid = run(shortlist, True)
    screen = run(list(range(len(ROWS))), False)
    finalists = top({i: x[0] for i, x in screen.items()})
    full = run(finalists, True)
    with open("ratings.csv", "w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(
            [
                "id",
                *NAMES,
                "rust",
                "screen",
                "screen_se",
                "hybrid_final",
                "hybrid_se",
                "full_final",
                "full_se",
            ]
        )
        for i, row in enumerate(ROWS):
            out.writerow(
                [
                    i,
                    *row,
                    predicted[i],
                    *screen[i],
                    *hybrid.get(i, ("", "")),
                    *full.get(i, ("", "")),
                ]
            )


if __name__ == "__main__":
    main(sys.argv[1])
