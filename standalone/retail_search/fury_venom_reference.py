"""M75. Isolate Venomcursed drivers, then replace their hosts in two auction snapshots.

Run from standalone with the M71 GILDRA_GEAR_WASM environment. M69 selects
fixed offers only. The web checker validates each single and joint purchase
against the original auction before any native fights.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .fury_build import Native
from .fury_combinations import combine, singletons
from .fury_confirm import settings
from .fury_lust_reference import N, SEED, uptime
from .fury_passive_reference import OILS, scenarios
from .fury_raid import CONSUMABLES
from .fury_rank import SQUISH_ANSWERS
from .fury_report import write
from .legacy_effect import simulate
from .market_effects import digest

# Driver, buff, M52 item. Trigger chance is 101% when RPPM is absent.
HOSTS = {"legs": (1307906, 1307910, 271878), "neck": (1317582, 1317581, 268265)}
LOTS = (("eu", 1403, 1293103326, 1293048323), ("us", 127, 1861944207, 1861086263))
REPO = Path(__file__).resolve().parents[2]


def offers(root):
    groups = singletons(root / "m69/bench/hybrid/rank.jsonl")
    for region, realm, neck, legs in LOTS:

        def lookup(which, auction):
            (row,) = [
                r
                for r in groups[realm]
                if r["parts"][0][0] == which and r["parts"][0][2] == auction
            ]
            return row

        a, b = lookup("NECK", neck), lookup("LEGS", legs)
        pair = combine(a, b)
        if not pair:
            raise ValueError("unavailable joint swap")
        for label, row in (("neck", a), ("legs", b), ("both", pair)):
            yield f"{region}_{label}_swap", {
                k: v for k, v in row.items() if k != "ratio"
            }


def verified(root):
    answers = root / "m69/answers.txt"
    if digest(answers) != SQUISH_ANSWERS:
        raise ValueError("unexpected allocations")
    receipts = list(offers(root))
    lines = [json.dumps(r, separators=(",", ":")) for _, r in receipts]
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "inputs.jsonl"
        path.write_text("\n".join(lines) + "\n")
        result = subprocess.run(
            [
                "node",
                "--experimental-transform-types",
                "--no-warnings",
                "--import",
                "./tests/auction/resolve.mjs",
                "scripts/replay-auction-fury-joint.mjs",
                root / "m49/catalog",
                answers,
                path,
            ],
            cwd=REPO / "apps/web",
            check=True,
            stdout=subprocess.PIPE,
            text=True,
            timeout=180,
        )
    for index, ((name, row), line, check) in enumerate(
        zip(receipts, lines, map(json.loads, result.stdout.splitlines()), strict=True)
    ):
        if (
            check["index"] != index
            or check["receipt"] != sha256(line.encode()).hexdigest()
            or check["cost"] != row["cost"]
            or check["realm"] != row["realm"]
            or not check["compatible"]
            or not check["priceVerified"]
            or check["lost"]
            or check["gained"]
        ):
            raise ValueError("unverified or set-changing purchase")
        yield name, row, check["levels"]


def disable(slots):
    return [
        f"override.spell_data=spell.{HOSTS[slot][0]}.{field}=0"
        for slot in slots
        for field in ("proc_chance", "rppm")
    ]


def controls(root):
    base = dict(commands=[], parts=[], realm="", cost=0)
    for label, disabled in (
        ("base_off", ("legs", "neck")),
        ("base_legs_only", ("neck",)),
        ("base_neck_only", ("legs",)),
        ("base", ()),
    ):
        yield label, base, [], disabled
    for name, row, levels in verified(root):
        # Auction swaps must remove the corresponding aura without overrides.
        yield name, row, levels, ()


def extract(name, row, levels, disabled, player):
    if (
        player["temporary_enchant"] != OILS
        or any(player[k] != "disabled" for k in CONSUMABLES)
        or player["specialization"] != "Fury Warrior"
    ):
        raise ValueError("unexpected actor or consumables")
    uptime(player["buffs"], 1)
    swaps = {
        slot.lower(): (key, auction, item, level)
        for (slot, key, auction, _, item), level in zip(
            row["parts"], levels, strict=True
        )
    }
    active = {}
    fields = {}
    durations = {}
    for slot, (_, buff, host) in HOSTS.items():
        key, auction, item, level = swaps.get(slot, ("", "", host, 344))
        gear = player["gear"][slot]
        if (
            gear["id"] != item
            or gear["ilevel"] != level
            or gear["unknown_bonus_count"]
            or gear["gildra_no_item_effects"] != (slot in swaps)
        ):
            raise ValueError("unexpected Venomcursed host")
        enabled = slot not in swaps and slot not in disabled
        buffs = [b["uptime"] for b in player["buffs"] if b.get("spell") == buff]
        if len(buffs) != int(enabled) or any(not 0 < x <= 100 for x in buffs):
            raise ValueError("unexpected Venomcursed uptime")
        active[slot + "_active"] = int(enabled)
        durations[slot + "_pct"] = sum(buffs)
        for key_name, value in (("key", key), ("auction", auction), ("item", item)):
            fields[slot + "_" + key_name] = value
    dps = player["collected_data"]["dps"]
    return dict(
        case=name,
        **active,
        realm=row["realm"],
        **fields,
        cost_copper=row["cost"],
        dps=dps["mean"],
        se=dps["mean_std_dev"],
        n=N,
        seed=SEED,
        **durations,
    )


def measure(root, output, workers):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    actors, spec, args = settings(root)
    opts = dict(scenarios(args, True))["combined"]
    jobs = list(controls(root))

    def fight(entry):
        name, row, levels, disabled = entry
        case = dict(spec=spec, changes=row["commands"], args=opts + disable(disabled))
        player = simulate(binary, actors, case, iterations=N, seed=SEED)
        return extract(name, row, levels, disabled, player)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(fight, jobs))
    with (REPO / "docs/gildra-engine/fury-passive-simc-m73.csv").open() as f:
        (baseline,) = [
            r
            for r in csv.DictReader(f)
            if r["case"] == "base" and r["mode"] == "combined"
        ]
    (base,) = [r for r in rows if r["case"] == "base"]
    if any(str(base[k]) != baseline[k] for k in ("dps", "se", "n", "seed")):
        raise ValueError("M73 reference drift")
    write(output, rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, choices=(1, 2), default=2)
    measure(**vars(p.parse_args()))
