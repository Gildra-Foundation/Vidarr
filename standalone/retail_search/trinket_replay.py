"""Audit native trinket drivers and both positions on trusted MID2 profiles."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import perf_counter

from .ring_replay import encode as encode_item
from .ring_upgrades import PROFILES
from .simc_live import MANIFEST, simulate_report, check_report
from .tarot import verify_variants
from . import native_cache
from .encounters import PRESETS

DRIVER = re.compile(
    r"Initializing item-based special effect .*? type=(equip|use) source=item driver=(\d+)\b"
)


def encode(change):
    return encode_item(change).removeprefix("gildra_candidate")


def drivers(path):
    out = defaultdict(list)
    with path.open() as f:
        if MANIFEST["build"] not in next(f):
            raise ValueError("item effect build drift")
        for line in f:
            if not line.lstrip().startswith("{"):
                continue
            values = line.split("{", 1)[1].split("}", 1)[0].split(",")
            _, spell, item, _, kind = map(int, values[:5])
            if item and spell:
                out[item].append(({1: "equip", 0: "use"}.get(kind, "other"), spell))
    return out


def bonus_types(path):
    out = defaultdict(set)
    with path.open() as f:
        if MANIFEST["build"] not in next(f):
            raise ValueError("bonus build drift")
        for line in f:
            if line.lstrip().startswith("{"):
                _, group, kind = map(int, line.split("{", 1)[1].split(",")[:3])
                out[group].add(kind)
    return out


def probe(binary, profile, first):
    with tempfile.TemporaryDirectory() as work:
        log = Path(work) / "debug.txt"
        report = Path(work) / "result.json"
        result = subprocess.run(
            [
                binary,
                profile,
                f"trinket1={first}",
                "trinket2=empty",
                "iterations=2",
                "threads=1",
                "max_time=1",
                "debug=1",
                f"output={log}",
                f"json2={report}",
            ],
            capture_output=True,
            timeout=60,
        )
        if result.returncode:
            raise ValueError("native_probe_failed")
        data = json.loads(report.read_bytes())
        if data["git_revision"] != MANIFEST["revision"]:
            raise ValueError("revision drift")
        actor = data["sim"]["players"][0]
        if "trinket2" in actor["gear"]:
            raise ValueError("occupied control")
        return actor["gear"].get("trinket1"), Counter(
            (kind, int(spell)) for kind, spell in DRIVER.findall(log.read_text())
        )


def inspect_effects(binary, source, profile, root, spec):
    name = "trinket" if spec == 72 else "frost-trinket"
    data = json.loads((root / f"{name}.input.json").read_bytes())
    db = drivers(source / "engine/dbc/generated/item_effect.inc")
    bonuses = bonus_types(source / "engine/dbc/generated/item_bonus.inc")
    empty, common = probe(binary, profile, "empty")
    if empty is not None or not common:
        raise ValueError("missing control")

    def inspect(v):
        change = v["change"]
        expected = sorted(db[change["itemId"]])
        try:
            item, active = probe(binary, profile, encode(change))
        except ValueError as e:
            if str(e) != "native_probe_failed":
                raise
            return dict(key=v["key"], error=str(e))
        if (
            not item
            or item["id"] != change["itemId"]
            or item["inventory_type"] != 12
            or common - active
        ):
            return dict(key=v["key"], error="host_mismatch")
        found = sorted((active - common).elements())
        return dict(
            key=v["key"],
            itemId=item["id"],
            level=item["ilevel"],
            empty=item["gildra_no_item_effects"],
            # ITEM_BONUS_ADD_ITEM_EFFECT needs separate driver resolution.
            baseDriversOnly=all(
                bonuses[b] and 23 not in bonuses[b] for b in change["bonusIds"]
            ),
            expected=expected,
            found=found,
        )

    with ThreadPoolExecutor(5) as pool:
        rows = list(pool.map(inspect, data["variants"]))
    if control := os.environ.get("GILDRA_TAROT_CONTROL"):
        verify_variants(
            binary, source, control, profile, spec, data["variants"], rows, encode
        )
    return dict(sha256=data["sha256"], rows=rows)


def group_loadouts(keys, variants):
    """Deduplicate only inside a single stage and profile, preserving slot order."""
    groups = defaultdict(list)
    for k in keys:
        left, right = k.split("+")
        request = tuple(
            (f"trinket{i}", encode(variants[key]["change"]))
            for i, key in enumerate((left, right), 1)
            if key
        )
        groups[request].append(k)
    return groups


def combat(binary, profile, root, spec, stage, *, allow_cache=True, cache_only=False):
    data = json.loads((root / f"trinkets-{spec}.input.json").read_bytes())
    proof = data.pop("sha256")
    if (
        data["spec"] != spec
        or data["profile"] != PROFILES[spec][1]
        or sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest() != proof
    ):
        raise ValueError("loadout drift")
    variants = {v["key"]: v for v in data["variants"]}
    n, seed = {
        "check": (2, 34000),
        "trace": (100, 34001),
        "screen": (100, 34001),
        "full": (750, 34002),
        "guard": (750, 34002),
        "fill": (750, 34002),
        "confirm": (2000, 34003),
        "hybrid": (2000, 34003),
        "reference": (2000, 34003),
        "selected": (2000, 34003),
        "oracle": (2000, 34003),
    }[stage.removeprefix("retained-")]
    keys = data["keys"]
    if stage == "trace":
        keys = [
            key
            for key in keys
            if "" in key.split("+")
            or all(variants[k]["setId"] == 1458 for k in key.split("+"))
        ]
    shortlist = (
        "confirm",
        "guard",
        "fill",
        "hybrid",
        "reference",
        "selected",
        "oracle",
    )
    if stage.startswith("retained-") or stage in shortlist:
        extra = json.loads((root / f"trinkets-{spec}.retained.json").read_bytes())
        if (
            extra != sorted(set(extra))
            or set(keys) & set(extra)
            or any(
                len(k.split("+")) != 2 or not all(v in variants for v in k.split("+"))
                for k in extra
            )
        ):
            raise ValueError("invalid retained slots")
        keys = extra if stage.startswith("retained-") else keys + extra
    if stage in shortlist:
        suffix = "keys" if stage == "confirm" else f"{stage}-keys"
        chosen = json.loads((root / f"trinkets-{spec}.{suffix}.json").read_bytes())
        if (
            chosen != sorted(set(chosen))
            or "+" not in chosen
            or not set(chosen) <= set(keys)
        ):
            raise ValueError("unknown finalists")
        keys = chosen

    def validate(k, report):
        left, right = k.split("+")
        result = check_report(report, spec, {}, n, seed, 120)
        actor = report["sim"]["players"][0]
        gear = actor["gear"]
        if (
            gear["main_hand"]["id"] != {72: 268213, 251: 268209}[spec]
            or gear["main_hand"]["set_id"] != 2070
        ):
            raise ValueError("Bite of Zul'jan weapon missing")
        for i, key in enumerate((left, right), 1):
            actual = gear[f"trinket{i}"]
            if not key:
                if actual["id"] != data["worn"][i - 1]["itemId"] or actual[
                    "set_id"
                ] != (2070 if i == 2 else 0):
                    raise ValueError("retained slot drift")
                continue
            v = variants[key]
            change = v["change"]
            attrs = dict(a.split("=", 1) for a in actual["encoded_item"].split(",")[1:])
            if (
                actual["id"] != change["itemId"]
                or not actual["name"]
                or actual["name"] == "gildra_candidate"
                or actual["ilevel"] != v["level"]
                or actual["inventory_type"] != 12
                or actual["set_id"] != v["setId"]
                or v["setId"] not in (0, 1458)
                or actual["gildra_no_item_effects"]
                != (not v["drivers"] and not v.get("inactiveUse"))
                or (
                    v.get("inactiveUse")
                    and (
                        (v["inactiveUse"], actual["id"], actual["set_id"])
                        not in {
                            (336126, 219931, 1458),
                            (336126, 245751, 1458),
                            (226221, 128978, 0),
                        }
                        or v["drivers"]
                        or any(
                            b.get("spell") == v["inactiveUse"] for b in actor["buffs"]
                        )
                        or any(
                            a.get("id") == v["inactiveUse"]
                            and a.get("num_executes", {}).get("mean", 0)
                            for a in actor["stats"]
                        )
                    )
                )
                or actual["unknown_bonus_count"]
                or not actual["content_tuning_known"]
                or sorted(int(x) for x in attrs.get("bonus_id", "").split("/") if x)
                != sorted(change.get("bonusIds", []))
            ):
                raise ValueError((k, actual["encoded_item"]))
        pieces = sum(gear[s]["set_id"] == 1458 for s in ("trinket1", "trinket2"))
        if pieces:
            if any(b.get("spell") == 365043 for b in actor["buffs"]) or any(
                a.get("id") == 365043 for a in actor["stats"]
            ):
                raise ValueError("unexpected PvP bonus in PvE")
            result["distinctionPieces"] = pieces
        if stage == "trace":
            hosts = {gear[s]["id"] for s in ("trinket1", "trinket2", "main_hand")}
            result["actions"] = [
                [
                    a["item_id"],
                    a["id"],
                    a["name"],
                    a["num_executes"]["mean"],
                    a.get("portion_aps", {}).get("mean", 0),
                ]
                for a in actor["stats"]
                if a.get("item_id") in hosts
                and a.get("num_executes", {}).get("mean", 0) > 0
            ]
            result["buffs"] = [
                [b["spell"], b["name"], b["start_count"], b["uptime"]]
                for b in actor["buffs"]
                if b.get("spell")
                and b.get("start_count", 0) > 0
                and b.get("uptime", 0) > 0
            ]
        return k, result

    groups = group_loadouts(keys, variants)

    def sample(request):
        report = simulate_report(binary, profile, dict(request), n, seed)
        results = [validate(k, report)[1] for k in groups[request]]
        if any(result != results[0] for result in results[1:]):
            raise ValueError("conflicting native aliases")
        return request, results[0]

    def evaluate(requests):
        with ThreadPoolExecutor(5) as pool:
            return dict(pool.map(sample, requests))

    cache = os.environ.get("GILDRA_TRINKET_CACHE")
    if cache_only and (
        not allow_cache or not cache or stage not in ("full", "retained-full")
    ):
        raise ValueError("coverage probe requires the full-pass cache")
    if allow_cache and cache and stage in native_cache.PHASES:
        signature = native_cache.signature(
            native_cache.engine_id(binary),
            data["profile"],
            spec,
            stage,
            n,
            seed,
            PRESETS["single"],
        )
        identities = {}
        for request, aliases in groups.items():
            proofs = {
                native_cache.identity(
                    signature,
                    request,
                    [variants[key] if key else None for key in k.split("+")],
                )
                for k in aliases
            }
            if len(proofs) != 1:
                raise ValueError("inconsistent validation for native aliases")
            identities[request] = proofs.pop()
        measured, calls = native_cache.execute(
            cache,
            signature,
            identities,
            native_cache.require_cached if cache_only else evaluate,
        )
    else:
        measured, calls = evaluate(groups), len(groups)
    scores = {
        key: dict(measured[request])
        for request, aliases in groups.items()
        for key in aliases
    }
    if stage == "trace":
        base = {b[0] for b in scores["+"]["buffs"]}
        for row in scores.values():
            row["buffs"] = [b for b in row["buffs"] if b[0] not in base]
    return dict(
        sha256=proof, scores=scores, simulations=calls, cacheHits=len(groups) - calls
    )


def run(binary, source, root, spec, stage, *, allow_cache=True, cache_only=False):
    start = perf_counter()
    name, digest = PROFILES[spec]
    profile = source / "profiles/MID2" / name
    if sha256(profile.read_bytes()).hexdigest() != digest:
        raise ValueError("profile drift")
    if stage == "effects":
        record = inspect_effects(binary, source, profile, root, spec)
    else:
        record = combat(
            binary,
            profile,
            root,
            spec,
            stage,
            allow_cache=allow_cache,
            cache_only=cache_only,
        )
    record.update(
        itemNames="dbc", profile=digest, spec=spec, revision=MANIFEST["revision"]
    )
    (root / f"trinkets-{spec}.{stage}.json").write_text(
        json.dumps(record, separators=(",", ":"), allow_nan=False)
    )
    print(spec, stage, perf_counter() - start, flush=True)


if __name__ == "__main__":
    binary, source, root, *stages = sys.argv[1:]
    for stage in stages:
        for spec in (72, 251):
            run(binary, Path(source), Path(root), spec, stage)
