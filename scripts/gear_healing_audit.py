"""Cross-check Retail timing evidence and preserve the original gear decisions."""

import hashlib
import json
import math
from collections import Counter
from pathlib import Path

FIELDS = (
    "swaps-before",
    "swaps",
    "profiles",
    "books",
    "boundaries-before",
    "boundaries",
    "timing",
)


def checksum(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def differences(expected, result):
    if set(expected) != set(result):
        raise ValueError("Missing or unexpected output")
    diff = []
    for key, value in expected.items():
        actual = result[key]
        if key == "casts":
            if not isinstance(actual, dict) or any(
                type(n) is not int or n <= 0 for n in actual.values()
            ):
                raise ValueError("Invalid cast counts")
            if actual != value:
                diff.append(key)
        elif (
            type(actual) not in (int, float) or not math.isfinite(actual) or actual < 0
        ):
            raise ValueError("Invalid measurement")
        elif abs(actual - value) > 1e-6:
            diff.append(key)
    return diff


def valid(previous, current, profiles, books, old_edges, edges, proof, spells):
    if not (
        checksum(previous)
        == "fca9b06db3db20f58c2376d5d58c58f4c11fae58ce132ee41fcef9173ceace9a"
        and checksum(old_edges)
        == "3ba4df31c5104bf87df2a31e0a7af41d40c4374dfeec4029d8f80a55c9a5df6f"
        and checksum(proof)
        == "fc2827f2536eada046384dfad78465db7deb0800a4b0c8f81ab6b60ec649da23"
        and checksum(books)
        == "5d5e5120d5b1a4ed0a9b20cb0351d2e44eeeadfb28eef1b4f84a45e11fbab0d3"
        and spells["rows"]
        == [dict(spec=k, **row) for k, v in books.items() for row in v]
        and len(profiles) == len(previous) == len(current) == 7
        and len(edges) == len(old_edges) == 280
        and len(proof) == 568
        and profiles
        == json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "apps/web/tests/farm-upgrades/healer-profiles.json"
            ).read_bytes()
        )
    ):
        return False
    totals = Counter()
    records = iter(proof)

    def check(group, position, old, new):
        r = next(records)
        if r["position"] != position or r["group"] != group:
            return False
        changes = differences(r["expected"], old)
        if changes:
            totals[group] += 1
        return changes == r["previousDifferences"] and not differences(
            r["expected"], new
        )

    for profile, old, new in zip(profiles, previous, current, strict=True):
        spec = profile["spec"]
        if (
            spec != new["spec"]
            or spec != old["spec"]
            or len(old["measured"]) != len(new["measured"])
        ):
            return False
        for opt, a, b in zip(
            profile["options"], old["measured"], new["measured"], strict=True
        ):
            model = b["roleGain"]["model"]
            before = a["roleGain"]["model"]
            if a != b | {
                "roleGain": b["roleGain"]
                | {"model": model | {"trials": before["trials"]}}
            }:
                return False
            if len(model["trials"]) != 2:
                return False
            for party, x, y in zip(
                (False, True), before["trials"], model["trials"], strict=True
            ):
                for key in ("base", "swap"):
                    if not check(
                        "profiles",
                        [spec, opt["slot"], opt["item"], party, key],
                        x[key],
                        y[key],
                    ):
                        return False
    for old, new in zip(old_edges, edges, strict=True):
        if old != new | {"trial": old["trial"]} or not check(
            "boundaries",
            [new["spec"], new["haste"], new["party"]],
            old["trial"],
            new["trial"],
        ):
            return False
    return totals == {"profiles": 20, "boundaries": 83} and next(records, None) is None
