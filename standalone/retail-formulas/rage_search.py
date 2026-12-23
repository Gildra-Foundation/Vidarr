"""Live comparison of resource-driven Fury screening with exhaustive SimC."""

from itertools import permutations
import json
from pathlib import Path
import subprocess
import sys
import tempfile


from prepare_weapons import WEAPONS
from rating_search import NAMES

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retail_search.search import search
from retail_search.final import verify

ROWS = [
    (hand, *ratings) for hand in (0, 1) for ratings in permutations((50, 200, 450, 600))
]
TRIALS = 800
SEED = 801234
WORKERS = 4


def predict(ids, workers=WORKERS):
    cache = json.loads(Path("tests/weapons.json").read_text())
    if (
        cache["revision"] != "18428cd"
        or tuple(w["encoded"] for w in cache["weapons"]) != WEAPONS
    ):
        raise ValueError("Unexpected weapon metadata")

    def encode(i):
        main, *ratings = ROWS[i]
        values = ratings + [
            cache["weapons"][j][k]
            for j in (main, 1 - main)
            for k in ("strength", "dps", "speed_ms", "average")
        ]
        return " ".join(map(str, values)) + "\n"

    command = [
        "target/release/examples/rage_search",
        str(workers),
        str(TRIALS),
        str(SEED),
    ]
    result = subprocess.check_output(
        command, input="".join(map(encode, ids)), text=True
    )
    scores = []
    for line in result.splitlines():
        dps, se, n = line.split()
        if int(n) != TRIALS:
            raise ValueError("Incomplete simulation")
        scores.append(dict(dps=float(dps), se=float(se), n=TRIALS, seed=SEED))
    return scores


def simulate(sim, i, n, seed):
    main, *ratings = ROWS[i]
    args = [f"gear_{key}_rating={v}" for key, v in zip(NAMES, ratings, strict=True)]
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "result.json"
        subprocess.run(
            [
                sim,
                "tests/rage.simc",
                "debug=0",
                "max_time=210",
                f"iterations={n+1}",
                f"seed={seed}",
                f"main_hand={WEAPONS[main]}",
                f"off_hand={WEAPONS[1-main]}",
                *args,
                f"json2={path}",
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        doc = json.loads(path.read_text())
    p = doc["sim"]["players"][0]
    if doc["git_revision"] != "18428cd" or any(
        (p["gear"][slot]["id"], p["gear"][slot]["ilevel"])
        != ((249277, 289), (251117, 299))[j]
        for j, slot in ((main, "main_hand"), (1 - main, "off_hand"))
    ):
        raise ValueError("Mismatched SimC inputs")
    d = p["collected_data"]["dps"]
    return dict(
        n=d["count"],
        seed=doc["sim"]["options"]["seed"],
        dps=d["mean"],
        se=d["mean_std_dev"],
    )


def benchmark(sim):
    keys = range(len(ROWS))

    def collect(i, n, seed):
        return simulate(sim, i, n, seed)

    data = dict(rows=ROWS)
    for mode, score, base, budgets in [
        ("hybrid", predict, 8110000, (500, 2000, 10000)),
        ("full", None, 8120000, (10000,)),
    ]:
        run = search(
            keys,
            score,
            collect,
            seed=base,
            budgets=budgets,
            reference_n=3000,
            workers=WORKERS,
        )
        data[mode] = run
        print(
            mode,
            run["screen_seconds"],
            run["total_seconds"],
            run["final"]["shortlist"],
            run["final"]["remaining"],
            flush=True,
        )
    data["fixed"] = verify(
        data["hybrid"]["final"]["shortlist"], collect, (10000,), 8130000
    )
    print("fixed", data["fixed"]["seconds"], data["fixed"]["remaining"], flush=True)
    if predict(keys, 1) != list(data["hybrid"]["scores"].values()):
        raise ValueError("Serial and parallel scores disagree")
    Path("rage_search.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    benchmark(sys.argv[1])
