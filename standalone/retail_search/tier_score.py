"""Reconstruct trusted gear from the original profile before confirmation."""

import json
from pathlib import Path
import sys
from . import tier, owned, depth
from .mixed import ROOT, evaluate


def score(binary, profiles, name, i, n):
    experiment, name = name.split(":") if ":" in name else ("tier", name)
    profile, seed, expected = {"tier": tier, "owned": owned, "depth": depth}[
        experiment
    ].scenario(profiles, name)
    data = json.loads((ROOT / f"{experiment}_{name}.json").read_bytes())
    if n not in (750, 2000) or not 0 <= i < len(expected["rows"]):
        raise ValueError("Invalid confirmation")
    row = expected["rows"][i]
    if any(
        data[k] != expected[k]
        for k in ("sha256", "market", "spec", "revision", "build")
    ) or any(data["rows"][i][k] != v for k, v in row.items()):
        raise ValueError("Fixture mismatch")
    return evaluate(binary, profile, data["spec"], row["gear"], n, seed + n * 1000 + i)[
        0
    ]


if __name__ == "__main__":
    binary, profiles, name, index, n = sys.argv[1:]
    print(
        json.dumps(
            score(
                Path(binary).resolve(),
                Path(profiles).resolve(),
                name,
                int(index),
                int(n),
            ),
            allow_nan=False,
        )
    )
