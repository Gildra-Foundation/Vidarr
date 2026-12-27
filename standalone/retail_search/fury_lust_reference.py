"""Measure Bloodlust on M52 Fury and seven fixed, effect-free auction swaps."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from math import isclose
from pathlib import Path

from .fury_raid import scenarios
from .fury_screen import offers
from .legacy_effect import simulate
from .market_thresholds import BUILD, digest

SPEC = "fury-warrior"
N, SEED = 2000, 191009
# Haste is a control assertion, never a SimC input. The market changes include
# other ratings, so compare paired on/off responses for each specific loadout.
SWAPS = (
    ("FINGER_2", 11, 1859552200, 753),
    ("FINGER_2", 3676, 1861008724, 812),
    ("FINGER_2", 1403, 1293153528, 870),
    ("FEET", 3676, 1861255231, 984),
    ("BACK", 3676, 1861190309, 1036),
    ("WAIST", 11, 1861577503, 1056),
    ("WAIST", 3676, 1858796579, 1082),
)


def cases(root):
    selected = {(s, r, a): h for s, r, a, h in SWAPS}
    found = {}
    for cmd, (realm, key, lot, slot, item, lost, gained) in offers(
        root / "m49/catalog", root / "m62/staged/rust.jsonl"
    ):
        ident = (slot, realm, lot[0])
        if ident not in selected:
            continue
        if lost or gained or ident in found:
            raise ValueError("ambiguous or set-changing swap")
        haste = selected[ident]
        found[ident] = dict(
            case=f"{slot.lower()}_{haste}",
            slot=slot,
            key=key,
            realm=realm,
            auction=lot[0],
            item=item,
            haste=haste,
            cmd=cmd,
        )
    if found.keys() != selected.keys():
        raise ValueError("missing Fury auction swap")
    yield dict(
        case="base", slot="", key="", realm="", auction="", item="", haste=1031, cmd=""
    )
    for ident in selected:
        yield found[ident]


def options(args, lust):
    replace = {
        "deterministic=1": "deterministic=0",
        "report_details=0": "report_details=1",
    }
    return [
        *(replace.get(a, a) for a in args),
        *dict(scenarios())["no_raid_or_consumables"],
        f"override.bloodlust={lust}",
    ]


def uptime(buffs, lust):
    found = [b for b in buffs if b["name"] == "bloodlust"]
    if not lust and not found:
        return 0.0
    if not lust or len(found) != 1:
        raise ValueError("unexpected Bloodlust presence")
    b = found[0]
    if (
        b["spell"] != 2825
        or b["start_count"] != 1
        or b["expire_count"] != 1
        or b["duration"] != 40
        or not isclose(b["default_value"], 0.3)
        or not isclose(b["uptime"], 100 / 3)
    ):
        raise ValueError("unexpected Bloodlust window")
    return b["uptime"]


def measure(root, output, workers):
    binary = root / "m51/simc/engine/simc"
    if digest(binary) != BUILD:
        raise ValueError("unexpected binary")
    actors = root / "m52/actors"
    args = json.loads((actors / SPEC / "plans.json").read_bytes())["args"]

    def fight(entry):
        info, lust = entry
        cmd = info["cmd"]
        job = dict(spec=SPEC, changes=[cmd] if cmd else [], args=options(args, lust))
        player = simulate(binary, actors, job, iterations=N, seed=SEED)
        if cmd:
            actual = player["gear"][cmd.split("=")[0]]
            if (
                actual["id"] != info["item"]
                or actual["unknown_bonus_count"]
                or not actual["gildra_no_item_effects"]
            ):
                raise ValueError("unexpected auction replacement")
        data = player["collected_data"]
        if data["buffed_stats"]["stats"]["haste_rating"] != info["haste"]:
            raise ValueError(f"haste mismatch for {info}")
        d = data["dps"]
        return dict(
            **{k: v for k, v in info.items() if k != "cmd"},
            lust=lust,
            uptime_pct=uptime(player["buffs"], lust),
            dps=d["mean"],
            se=d["mean_std_dev"],
            n=N,
            seed=SEED,
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(
            pool.map(fight, ((row, lust) for row in cases(root) for lust in (0, 1)))
        )
    with output.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, default=4)
    measure(**vars(p.parse_args()))
