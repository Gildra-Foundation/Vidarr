"""Drive the web auction planner with real SimC measurements on trusted profiles."""

import argparse
import hashlib
from math import hypot
from .ring_oracle import check_screen, check_upgrades
import json
from pathlib import Path
import subprocess
from time import perf_counter

from .market_probe import WEB
from .simc_live import simulate_report, check_report, measure, MANIFEST
from .final import verify, Sample
from .audit import audit

ROOT = Path(__file__).parents[1] / "retail-formulas/tests"
SLOTS = {"FINGER_1": "finger1", "FINGER_2": "finger2"}
# Checked unique rings in the pinned Live tables. Other items require catalog resolution.
RINGS = {
    268252: "apex_brutes_claw_ring",
    273792: "band_of_the_amani_warlord",
    268249: "vile_alchemists_band",
}
FIELDS = "id name inventory_type item_class item_subclass unique_equipped required_level required_profession_id unknown_bonus_count ilevel socket_colors encoded_item".split()


def encode(offer):
    if offer["contextId"] or offer["modifiers"] or offer["itemId"] not in RINGS:
        raise ValueError("Unverified ring variant")
    value = f'{RINGS[offer["itemId"]]},id={offer["itemId"]}'
    if offer["bonusIds"]:
        value += ",bonus_id=" + "/".join(map(str, offer["bonusIds"]))
    return value


def inspect(binary, path, spec, rings, variants):
    def resolve(overrides):
        data = simulate_report(binary, path, overrides, 2, 900)
        check_report(data, spec, overrides, 2, 900, 120)
        return data["sim"]["players"][0]["gear"]

    base = resolve(rings)
    loadout = []
    for slot, key in SLOTS.items():
        item = base[key]
        loadout.append(
            dict(
                slotType=slot,
                itemId=item["id"],
                inventoryType=item["inventory_type"],
                itemSubclassId=item["item_subclass"],
                uniqueEquipped=item["unique_equipped"],
            )
        )
    metadata = {}
    for key, offer in variants.items():
        gear = resolve({"finger1": encode(offer)})
        metadata[key] = {field: gear["finger1"][field] for field in FIELDS}
    return dict(loadout=loadout, metadata=metadata)


def run(binary, path, spec, market, n, seed, *, limits=None, regional=None):
    started = perf_counter()
    cls, name = MANIFEST["specs"][str(spec)]
    if path.stem.split("_", 1)[1].upper() != name:
        raise ValueError("Wrong profile")
    rings = {}
    for key in SLOTS.values():
        (rings[key],) = [
            line.split("=", 1)[1]
            for line in path.read_text().splitlines()
            if line.startswith(key + "=")
        ]
    screens = []
    with subprocess.Popen(
        [
            "node",
            "--experimental-transform-types",
            "--no-warnings",
            "--import",
            "./tests/auction/resolve.mjs",
            "scripts/assemble-ring-lots.mjs",
        ],
        cwd=WEB,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:

        def send(message):
            print(json.dumps(message, allow_nan=False), file=proc.stdin, flush=True)

        def receive():
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("Planner exited without a complete result")
            return json.loads(line)

        send(
            dict(
                market=market,
                specId=spec,
                classId=cls,
                regional=regional,
                engine=dict(build=MANIFEST["build"], revision=MANIFEST["revision"]),
            )
        )
        variants = receive()["variants"]
        catalog = inspect(binary, path, spec, rings, variants)
        send(catalog)
        while True:
            message = receive()
            if message.get("complete"):
                break
            receipt = message["receipt"]
            gear = rings.copy()
            for item in receipt["result"]["purchases"]:
                gear[SLOTS[item["slotType"]]] = encode(variants[item["variantKey"]])
            if "enhancement" in receipt["result"]:
                config = receipt["result"]["enhancement"]["configuration"]
                for slot in config["slots"]:
                    key = SLOTS[slot["slotType"]]
                    if any(slot["gemIds"]):
                        gear[key] += ",gem_id=" + "/".join(map(str, slot["gemIds"]))
                    if slot["enchantId"]:
                        gear[key] += ",enchant_id=" + str(slot["enchantId"])
            row = measure(binary, path, spec, gear, n, seed + len(screens))
            screens.append(dict(receipt=receipt, gear=gear, sample=row))
            sample = Sample.from_simc(n, row["dps"], row["se"])
            send(
                dict(
                    dps=sample.dps,
                    dpsError=1.96 * sample.se,
                    confidence=95,
                    iterations=n,
                    engine="SimulationCraft " + MANIFEST["revision"],
                )
            )
        proc.stdin.close()
        if proc.wait(timeout=10):
            raise RuntimeError("Planner failed")
    check_screen(
        market,
        catalog,
        [s for s in screens if "enhancement" not in s["receipt"]["result"]],
        message,
    )
    if regional is not None:
        check_upgrades(regional, catalog, screens)
    screened = perf_counter()
    order = sorted(range(len(screens)), key=lambda i: -screens[i]["sample"]["dps"])

    def sample(i, count, trial_seed):
        return measure(binary, path, spec, screens[i]["gear"], count, trial_seed)

    base = next(
        i for i, row in enumerate(screens) if not row["receipt"]["result"]["purchases"]
    )
    policy = {} if limits is None else {"baseline": base}
    budgets = (n,) if limits is None else limits
    final = verify(order[:5], sample, budgets, seed + len(screens), **policy)
    audit(final, budgets, seed + len(screens), **policy)
    extra = None
    if base in final["scores"]:
        baseline = Sample(**final["scores"][base])
    else:
        extra = sample(base, n, seed + len(screens) + 5)
        baseline = Sample.from_simc(n, extra["dps"], extra["se"])
    leader = Sample(**final["scores"][final["winner"]])
    gain = leader.dps - baseline.dps
    chosen = (
        final["winner"]
        if final["resolved"] and gain > final["z"] * hypot(leader.se, baseline.se)
        else base
    )
    return dict(
        **({"limits": limits} if limits is not None else {}),
        **({"regional": regional} if regional else {}),
        profile=path.name,
        baseline_sample=extra,
        baseline_dps=baseline.dps,
        delta_pct=100 * gain / baseline.dps,
        chosen=chosen,
        market_sha256=hashlib.sha256(
            json.dumps(market, sort_keys=True).encode()
        ).hexdigest(),
        spec=spec,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        catalog=catalog,
        screen=screens,
        assembly=message,
        final=final,
        screen_seconds=screened - started,
        total_seconds=perf_counter() - started,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("path", type=Path)
    parser.add_argument("spec", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--samples", type=int, default=50)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--limits", type=int, nargs="+")
    parser.add_argument("--regional", type=Path)
    args = parser.parse_args()
    market = json.loads((ROOT / "ring_lots.json").read_bytes())
    report = run(
        args.binary,
        args.path,
        args.spec,
        market,
        args.samples,
        args.seed if args.seed is not None else 410000000 + args.spec * 1000,
        limits=args.limits,
        regional=json.loads(args.regional.read_bytes()) if args.regional else None,
    )
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(
        args.spec,
        len(report["screen"]),
        report["final"]["shortlist"],
        report["total_seconds"],
    )
