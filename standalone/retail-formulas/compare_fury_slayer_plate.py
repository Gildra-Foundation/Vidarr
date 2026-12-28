"""Offline audit of six frozen, zero-set Slayer estimates against M70.

Only the report reader sees the archived observations. The Rust executable
consumes only the original static profile inputs and weapon metadata.
"""

import csv
from hashlib import sha256
from math import hypot, isclose, isfinite
from pathlib import Path
from statistics import mean

from measure_fury_storm_horizon import require

REPORT = (
    Path(__file__).resolve().parents[2]
    / "docs/gildra-engine/fury-rotation/hybrid/slayer-haste"
)
FROZEN = "c0a7e4ce21780c44ca17bd63d174b8e5802656ea962f5daad6d8bc8fcce4592a"
CASES = (("plate", 0), ("plate", 1), ("jade", 0))


def rows(path):
    data = {}
    with path.open(newline="") as stream:
        for r in csv.DictReader(stream):
            key = r.pop("case"), int(r.pop("extra")), int(r.pop("main"))
            values = {k: float(v) for k, v in r.items()}
            require(key not in data and all(map(isfinite, values.values())), key)
            require(
                values["seconds"] == 150 and min(values["dps"], values["se"]) > 0, key
            )
            data[key] = values
    require(set(data) == {(*k, i) for k in CASES for i in (0, 1)}, path)
    return data


def compare(folder):
    frozen = folder / "plate.csv"
    require(sha256(frozen.read_bytes()).hexdigest() == FROZEN, "frozen Rust forecast")
    forecast = rows(frozen)
    reference = rows(folder / "plate-reference.csv")
    errors, changes, wins = [], [], 0
    for case in CASES:
        a, b = [forecast[(*case, i)] for i in (0, 1)]
        x, y = [reference[(*case, i)] for i in (0, 1)]
        require(a["seed"] == b["seed"] and x["seed"] != y["seed"], case)
        for i, (r, q) in enumerate(((a, x), (b, y))):
            require(r["groups"] == 16384 and q["groups"] == 5000, case)
            for k in ("strength", "armor", "crit", "haste", "mastery", "vers"):
                require(isclose(r[k], q[k], abs_tol=1e-8, rel_tol=0), (case, k))
            delta = r["dps"] - q["dps"]
            bias = 100 * delta / q["dps"]
            z = delta / hypot(r["se"], q["se"])
            errors.append(abs(bias))
            print(
                *case,
                i,
                "DPS diff %",
                bias,
                "combined SE units",
                z,
                "Rampage delta",
                r["rampages"] - q["rampages"]
            )
        gain = b["gain_pct"]
        require(
            a["gain_pct"] == a["gain_se_pp"] == 0
            and b["gain_se_pp"] >= 0
            and isclose(gain, 100 * (b["dps"] / a["dps"] - 1)),
            case,
        )
        ratio = y["dps"] / x["dps"]
        other = 100 * (ratio - 1)
        # Separate archived seeds. Rust uses paired groups and reports the
        # delta-method error including the covariance of the two forecasts.
        se = 100 * hypot(y["se"], ratio * x["se"]) / x["dps"]
        changes.append(abs(gain - other))
        wins += (gain > 0) == (other > 0)
        print(
            *case,
            "Rust gain %",
            gain,
            "archived gain %",
            other,
            "archived SE pp",
            se,
            "diff pp",
            gain - other,
            "combined SE pp",
            hypot(se, b["gain_se_pp"])
        )
    print(
        "mean/max DPS diff %",
        mean(errors),
        max(errors),
        "mean/max gain diff pp",
        mean(changes),
        max(changes),
        "same winner",
        wins,
        "of",
        len(CASES),
    )


if __name__ == "__main__":
    compare(REPORT)
