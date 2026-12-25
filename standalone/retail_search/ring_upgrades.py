"""Cross-check catalog-priced EU ring purchases on trusted level 90 profiles."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter

from .ring_replay import encode
from .simc_live import simulate_report, check_report, MANIFEST

PROFILES = {
    72: (
        "MID2_Warrior_Fury.simc",
        "e872cca507063e3d63b84e522688b4ad44b2f7f7664e50e3f5553cf3f858088c",
    ),
    251: (
        "MID2_Death_Knight_Frost.simc",
        "e4b1548df5fe2a13aaa6be8bcfa12694870f360e612655db373e8f047e566e1a",
    ),
}


def group_requests(cases, variants, keys):
    """Reuse only identical native arguments within one profile, seed and stage."""
    groups = {}
    for k in keys:
        overrides = {}
        hosts = cases[k]
        for i, h in enumerate(hosts, 1):
            item = "empty"
            if h:
                item = encode(variants[h["variant"]]["change"])
                if h["gem"]:
                    item += f",gem_id={h['gem']}"
                if h["enchant"]:
                    item += f",enchant_id={h['enchant']}"
            overrides[f"finger{i}"] = item
        groups.setdefault(tuple(overrides.items()), []).append(k)
    return groups


def check_gear(gear, hosts, variants, k):
    for i, h in enumerate(hosts, 1):
        actual = gear.get(f"finger{i}")
        if not h:
            if actual is not None:
                raise ValueError("slot was not cleared")
            continue
        v = variants[h["variant"]]
        attrs = dict(a.split("=", 1) for a in actual["encoded_item"].split(",")[1:])
        if (
            actual["id"] != v["change"]["itemId"]
            or actual["ilevel"] != v["level"]
            or actual["inventory_type"] != 11
            or not actual["gildra_no_item_effects"]
            or int(attrs.get("gem_id", 0)) != h["gem"]
            or int(attrs.get("enchant_id", 0)) != h["enchant"]
            or sorted(int(x) for x in attrs.get("bonus_id", "").split("/") if x)
            != sorted(v["change"].get("bonusIds", []))
        ):
            raise ValueError((k, actual["encoded_item"]))


def run(binary, profiles, root, spec, stage):
    start = perf_counter()
    name, digest = PROFILES[spec]
    profile = profiles / name
    if sha256(profile.read_bytes()).hexdigest() != digest:
        raise ValueError("profile drift")
    prefix = f"upgrades-{spec}"
    data = json.loads((root / f"{prefix}.input.json").read_bytes())
    proof = data.pop("sha256")
    if (
        data["spec"] != spec
        or sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest() != proof
    ):
        raise ValueError("market drift")
    variants = {v["key"]: v for v in data["variants"]}
    n, seed = {
        "check": (2, 32600),
        "screen": (100, 32601),
        "full": (750, 32602),
        "confirm": (2000, 32603),
        "audit": (2000, 32604),
    }[stage]
    keys = sorted(data["cases"])
    if stage == "audit":
        # One orientation per purchase, before consulting any scores.
        for key in keys:
            other = "+".join(reversed(key.split("+")))
            if data["cases"].get(other) != data["cases"][key][::-1]:
                raise ValueError("unpaired assignment")
        keys = [k for k in keys if k <= "+".join(reversed(k.split("+")))]
    if stage == "confirm":
        keys = json.loads((root / f"{prefix}.keys.json").read_bytes())
        if keys != sorted(set(keys)) or "+" not in keys:
            raise ValueError("invalid finalist keys")

    groups = group_requests(data["cases"], variants, keys)

    def sample(request):
        overrides = dict(request)
        report = simulate_report(binary, profile, overrides, n, seed)
        result = check_report(report, spec, {}, n, seed, 120)
        gear = report["sim"]["players"][0]["gear"]
        # Keep every physical receipt and validate each metadata proof independently.
        for k in groups[request]:
            check_gear(gear, data["cases"][k], variants, k)
        return request, result

    with ThreadPoolExecutor(5) as pool:
        measured = dict(pool.map(sample, groups))
    scores = {k: measured[req] for req, aliases in groups.items() for k in aliases}
    scores = {k: scores[k] for k in keys}
    record = dict(
        sha256=proof, profile=digest, revision=MANIFEST["revision"], scores=scores
    )
    (root / f"{prefix}.{stage}.json").write_text(
        json.dumps(record, separators=(",", ":"), allow_nan=False)
    )
    print(spec, stage, len(scores), len(groups), perf_counter() - start, flush=True)


if __name__ == "__main__":
    binary, profiles, root, *stages = sys.argv[1:]
    for stage in stages:
        for spec in (251, 72):
            run(binary, Path(profiles), Path(root), spec, stage)
