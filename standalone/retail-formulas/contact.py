"""Short approaches with Charge, sampled on the SimC movement ticker."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from math import isfinite
from statistics import mean
import subprocess
import gem_grid as g
import sys
import json
from melee_control import arguments, CASES
from rage_reference import reference

DISTANCES = (7.9, 15, 24)
GRID = [(distance, *case) for distance in DISTANCES for case in CASES]
OUT = Path("tests/contact.json")


def simulate(i, trials=5000):
    distance, profile, key = GRID[i]
    args = arguments((profile, key))
    d = reference(
        (150, 0),
        extra=[
            *args,
            f"raid_events+=/movement,first=10,cooldown=10,distance={distance}",
        ],
        seed_offset=33000000 + i,
        native=True,
        unhinged=True,
        export_talents=True,
        equipped=True,
        voidclaw=profile == "MID1",
        lining=True,
        trials=trials,
    )
    if (
        "talents=" + d["talents"] not in args
        or d["movement_starts"] != 14
        or d["charges"] <= 1
    ):
        raise ValueError((i, d["charges"], d["movement_starts"], d["movement"]))
    return dict(
        case=GRID[i],
        n=trials,
        **{
            k: d[k]
            for k in (
                "seed",
                "ratings",
                "movement",
                "movement_starts",
                "charges",
                "dps",
                "se",
                "swings",
                "rampages",
                "auto",
                "dot",
            )
        },
    )


if __name__ == "__main__" and len(sys.argv) > 1:
    with ThreadPoolExecutor(4) as pool:
        result = list(pool.map(simulate, range(len(GRID))))
    OUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


def predict(distance, profile, keys, n):

    flag = "--trinket-effects" if profile == "MID1" else "--mid2"
    lines = list(g.lines(profile))
    out = subprocess.check_output(
        [
            "target/release/examples/rage_search",
            "2",
            str(n),
            "34000000",
            "--native",
            "150",
            "--phases",
            "tests/approach.txt",
            "--approach",
            str(distance),
            "--contact-metrics",
            flag,
            str(g.PROFILES[profile].PROFILE),
        ],
        input="".join(lines[i] for i in keys),
        text=True,
    )
    return [list(map(float, s.split())) for s in out.splitlines()]


def report(n):
    data = json.loads(OUT.read_text())
    if [tuple(r["case"]) for r in data] != GRID:
        raise ValueError("Contact grid")
    errors, gains = [], []
    for i, r in enumerate(data):
        if (
            r["seed"] != 33793150 + i
            or r["n"] != 5000
            or r["movement_starts"] != 14
            or r["charges"] <= 1
        ):
            raise ValueError("Contact sample")
        _, profile, key = GRID[i]
        if list(map(float, list(g.lines(profile))[key].split()[:4])) != r["ratings"]:
            raise ValueError("Rating drift")
    for distance in DISTANCES:
        for profile in ("MID1", "MID2"):
            rows = [r for r in data if r["case"][:2] == [distance, profile]]
            keys = [r["case"][2] for r in rows]
            results = predict(distance, profile, keys, n)
            for d, (avg, se, count, *metrics) in zip(rows, results, strict=True):
                if (
                    count != n
                    or len(metrics) != 3
                    or not (
                        isfinite(se)
                        and se > 0
                        and all(isfinite(x) and x > 0 for x in [avg, *metrics])
                    )
                ):
                    raise ValueError("Invalid model result")
                errors.append(abs(100 * (avg / d["dps"] - 1)))
                print(
                    d["case"],
                    round(100 * (avg / d["dps"] - 1), 3),
                    [
                        round(a - d[k], 3)
                        for a, k in zip(
                            metrics, ("charges", "swings", "rampages"), strict=True
                        )
                    ],
                    flush=True,
                )
            gain = 100 * (
                results[1][0] / results[0][0] - rows[1]["dps"] / rows[0]["dps"]
            )
            print("gain", round(gain, 3))
            gains.append(abs(gain))
    print(
        "Maximum DPS error (%)",
        max(errors),
        "Mean absolute gain error (pp)",
        mean(gains),
    )
    if not (max(errors) <= 0.5 and mean(gains) <= 0.2):
        raise ValueError("Contact regression")


if __name__ == "__main__" and len(sys.argv) == 1:
    report(5000)
