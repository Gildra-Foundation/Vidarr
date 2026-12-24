"""Measure one verified mixed-market finalist in a fresh SimC process."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from .mixed import CASES, ROOT, evaluate, plans


def score(binary, profiles, name, i, n):
    spec, tag, seed = CASES[name]
    if n not in (750, 2000):
        raise ValueError("Invalid precision")
    profile = profiles / f"MID2_{tag}.simc"
    data = json.loads((ROOT / f"mixed_{name}.json").read_bytes())
    raw = (ROOT / "mixed_lots.json").read_bytes()
    if (
        data["market_sha256"] != sha256(raw).hexdigest()
        or data["sha256"] != sha256(profile.read_bytes()).hexdigest()
    ):
        raise ValueError("Snapshot mismatch")
    row = plans(spec, json.loads(raw))[i]
    if row["gear"] != data["rows"][i]["gear"]:
        raise ValueError("Gear mismatch")
    return evaluate(binary, profile, spec, row["gear"], n, seed + n * 1000 + i)[0]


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
