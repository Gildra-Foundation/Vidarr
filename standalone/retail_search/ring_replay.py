"""Measure physical ring replacements on a trusted, unchanged MID2 profile."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter

from .simc_live import simulate_report, check_report, MANIFEST


def encode(change):
    fields = ["gildra_candidate", f"id={change['itemId']}", "source=local"]
    if change.get("contextId"):
        fields.append(f"context={change['contextId']}")
    mods = {m["type"]: m["value"] for m in change.get("modifiers", [])}
    if len(mods) != len(change.get("modifiers", [])) or set(mods) - {
        9,
        28,
        29,
        30,
        *range(38, 52),
    }:
        raise ValueError("unverified modifier")
    if 9 in mods:
        if not 1 <= mods[9] <= 90:
            raise ValueError("unverified drop level")
        fields.append(f"drop_level={mods[9]}")
    if 28 in mods:
        fields.append(f"content_tuning={mods[28]}")
    stats = [str(mods[t]) for t in (29, 30) if t in mods]
    if stats:
        fields.append("crafted_stats=" + "/".join(stats))
    if change.get("bonusIds"):
        fields.append("bonus_id=" + "/".join(map(str, change["bonusIds"])))
    return ",".join(fields)


def run(binary, profile, root, stage):
    start = perf_counter()
    inputs = json.loads((root / "pairs.input.json").read_bytes())
    fingerprint = {k: v for k, v in inputs.items() if k != "sha256"}
    if (
        sha256(json.dumps(fingerprint, separators=(",", ":")).encode()).hexdigest()
        != inputs["sha256"]
    ):
        raise ValueError("ring plan changed")
    variants = {v["key"]: v for v in inputs["variants"]}
    proof = json.loads((root / "ring.scores.json").read_bytes())
    if proof["sha256"] != inputs["source"]:
        raise ValueError("market proof changed")
    meta = {v["key"]: v for v in proof["variants"]}
    digest = sha256(profile.read_bytes()).hexdigest()
    if digest != "e872cca507063e3d63b84e522688b4ad44b2f7f7664e50e3f5553cf3f858088c":
        raise ValueError("unexpected MID2 profile")
    n, seed = {
        "check": (2, 11520),
        "screen": (100, 11521),
        "full": (750, 11522),
        "confirm": (2000, 11523),
    }[stage]
    requests = {"+", "empty+empty"}
    for pair in inputs["pairs"]:
        requests.add(pair)
        requests.add("+".join(v or "empty" for v in pair.split("+")))
    if stage == "confirm":
        chosen = set(json.loads((root / "confirm.keys.json").read_bytes()))
        if not chosen or not chosen.issubset(requests):
            raise ValueError("unknown finalists")
        requests = chosen

    def sample(pair):
        overrides = {}
        keys = pair.split("+")
        for i, k in enumerate(keys, 1):
            if k:
                overrides[f"finger{i}"] = (
                    "empty" if k == "empty" else encode(variants[k]["change"])
                )
        data = simulate_report(binary, profile, overrides, n, seed)
        result = check_report(data, 72, {}, n, seed, 120)
        gear = data["sim"]["players"][0]["gear"]
        for i, k in enumerate(keys, 1):
            actual = gear.get(f"finger{i}")
            if k == "empty":
                if actual is not None:
                    raise ValueError("slot not cleared")
            elif not k:
                worn = inputs["worn"][i - 1]
                if (
                    actual["id"] != worn["itemId"]
                    or actual["unique_equipped"] != worn["uniqueEquipped"]
                ):
                    raise ValueError("original ring changed")
            else:
                native = meta[k]
                if (
                    actual["id"] != native["itemId"]
                    or actual["ilevel"] != native["itemLevel"]
                    or actual["inventory_type"] != 11
                    or not actual["gildra_no_item_effects"]
                    or actual["gildra_applied_stats_v1"] != native["appliedStatsV1"]
                ):
                    raise ValueError(("variant mismatch", k, actual["encoded_item"]))
        return pair, result

    with ThreadPoolExecutor(5) as pool:
        scores = dict(pool.map(sample, sorted(requests)))
    report = dict(
        sha256=inputs["sha256"],
        profile=digest,
        revision=MANIFEST["revision"],
        scores=scores,
    )
    (root / f"{stage}.json").write_text(
        json.dumps(report, separators=(",", ":"), allow_nan=False)
    )
    print(stage, len(scores), perf_counter() - start, flush=True)


if __name__ == "__main__":
    binary, profile, root, *stages = sys.argv[1:]
    for stage in stages:
        run(binary, Path(profile), Path(root), stage)
