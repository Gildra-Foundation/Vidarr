"""Verify level-81 static snapshots and first-event AP against the pinned native build."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from .fury81_combat import SEED
from .fury81_probe import PROFILE, profile, report_name
from .fury81_screen import commands, plans
from .fury_build import Native
from .fury_report import write

SOURCE = Path(__file__).resolve().parents[2] / "docs/gildra-engine/fury81-controls.csv"
HANDS = ("main_hand", "off_hand")
PLATE = ("head", "shoulders", "chest", "waist", "legs", "feet", "wrists", "hands")
STATS = "strength armor displayed_ap white_ap main_ap off_ap crit_rating haste_rating mastery_rating versatility_rating crit haste mastery versatility reduction".split()
METADATA = "cf8737c929441ffd7e6072e1338283099f5aad09ae295494c4f7bdaee9ef2be0"


def encode(gear, mode):
    """Input is bare static equipment with no answers from the combat trace."""
    if len(gear) != 16:
        raise ValueError("incomplete equipment")
    values = [v["gildra_applied_stats_v1"] for v in gear.values()]
    if any(len(row) != 46 or any(not 0 <= x == int(x) for x in row) for row in values):
        raise ValueError("invalid stats")
    stats = list(map(sum, zip(*values, strict=True)))
    if any(x and i not in (0, 2, 27, 28, 29, 30, 36) for i, x in enumerate(stats)):
        raise ValueError("unexpected stat")
    plate = all(
        (gear[slot]["item_class"], gear[slot]["item_subclass"]) == (4, 4)
        for slot in PLATE
    )
    fields = [
        mode,
        int(stats[0]),
        int(stats[36]),
        str(plate).lower(),
        *map(int, stats[27:31]),
    ]
    for slot in HANDS:
        hand = gear[slot]["gildra_weapon"]
        speed = hand["speedSeconds"] * 1000
        if abs(speed - round(speed)) > 1e-6:
            raise ValueError("invalid speed")
        fields.extend([hand["minDamage"], hand["maxDamage"], hand["dps"], round(speed)])
    return " ".join(map(str, fields)) + "\n"


def reference(binary, overrides, mode):
    """Force an immediate Raging Blow so both hands are sampled before any other GCD."""
    extras = []
    if mode in ("bare", "oils"):
        extras.append("optimal_raid=0")
    if mode in ("bare", "oils", "raid"):
        extras += [
            "potion=disabled",
            "food=disabled",
            "augmentation=disabled",
            "flask=disabled",
        ]
    if mode in ("bare", "raid"):
        extras.append("temporary_enchant=disabled")
    potion = "potion/" if mode == "potion" else ""
    with TemporaryDirectory() as work:
        subprocess.run(
            [
                binary,
                PROFILE,
                *overrides,
                *extras,
                "iterations=1",
                "threads=1",
                "max_time=1",
                "fixed_time=1",
                "vary_combat_length=0",
                f"seed={SEED}",
                "debug=1",
                "output=debug.txt",
                f"actions.precombat=flask/food/augmentation/{potion}snapshot_stats",
                "actions=auto_attack/raging_blow",
                "json=stats.json,version=2",
            ],
            cwd=work,
            capture_output=True,
            check=True,
            timeout=30,
        )
        report = json.loads((Path(work) / "stats.json").read_bytes())
        log = (Path(work) / "debug.txt").read_text()
    (actor,) = report["sim"]["players"]
    if (
        report["git_revision"],
        report["no_networking"],
        actor["level"],
        actor["race"],
        actor["talents"],
    ) != (
        "18428cd",
        True,
        81,
        "blood_elf",
        profile().split("talents=")[1].splitlines()[0],
    ):
        raise ValueError("unverified native actor")

    def power(name):
        (ap,) = {
            int(v)
            for v in re.findall(
                rf"^0\.000 Fury81 {name} Fluffy_Pillow: snapshot_flags=.* ap=(\d+) ",
                log,
                re.M,
            )
        }
        return ap

    (armor,) = set(re.findall(r"from armor \(armor=(\d+), armor coeff=(\d+)\)", log))
    target, coefficient = map(float, armor)
    snap = actor["collected_data"]["buffed_stats"]
    s = snap["stats"]
    values = [
        snap["attribute"]["strength"],
        s["armor"],
        s["attack_power"],
        power("auto_attack_mh"),
        power("raging_blow_mh"),
        power("raging_blow_oh"),
        s["crit_rating"],
        s["haste_rating"],
        s["mastery_rating"],
        s.get("versatility_rating", 0),
        s["attack_crit"],
        s["haste_pct"],
        s["mastery_value"],
        s["damage_versatility"],
        target / (target + coefficient),
    ]
    return actor["gear"], values


def purchases(folder, owned):
    metadata = (folder / "metadata.jsonl").read_bytes()
    if sha256(metadata).hexdigest() != METADATA:
        raise ValueError("changed level-81 market")
    items = {
        json.dumps(r["change"], sort_keys=True): r["item"]
        for r in map(json.loads, metadata.splitlines())
        if "item" in r
    }
    with SOURCE.open() as f:
        for market, control in zip(plans(folder), csv.DictReader(f), strict=True):
            if (market["snapshot"], market["realm"]) != (
                control["snapshot"],
                int(control["realm"]),
            ):
                raise ValueError("mismatched market")
            (selected,) = [
                row
                for row in market["rows"]
                if sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
                == control["receipt"]
            ]
            gear = owned.copy()
            for item in selected["parts"]:
                gear[report_name(item["slot"])] = items[
                    json.dumps(item["change"], sort_keys=True)
                ]
            yield f'{market["snapshot"]}/{market["realm"]}', commands(selected), gear


def compare(exe, gear, mode, native):
    data = subprocess.check_output(
        [exe, PROFILE], input=encode(gear, mode), text=True, timeout=10
    )
    rust = list(map(float, data.split()))
    errors = {}
    for key, a, b in zip(STATS, rust, native, strict=True):
        if not abs(a - b) < 1e-10:
            raise ValueError(f"{key} Rust {a}, SimC {b}")
        errors[key] = abs(a - b)
    return dict(
        zip(STATS, [round(v, 12) for v in rust], strict=True),
        max_abs_error=max(errors.values()),
    )


def run(root, folder, exe, out):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    owned, bare = reference(binary, (), "bare")
    rows = [dict(case="owned", mode="bare", **compare(exe, owned, "bare", bare))]

    def check(name, mode, commands, gear):
        actual, native = reference(binary, commands, mode)
        if actual.keys() != gear.keys() or any(
            actual[k][field] != item[field]
            for k, item in gear.items()
            for field in ("id", "ilevel", "encoded_item")
        ):
            raise ValueError("changed slot")
        rows.append(dict(case=name, mode=mode, **compare(exe, gear, mode, native)))

    for mode in ("raid", "oils", "full", "potion"):
        check("owned", mode, (), owned)
    reversed_gear = dict(
        owned, main_hand=owned["off_hand"], off_hand=owned["main_hand"]
    )
    swaps = [s + "=" + reversed_gear[s]["encoded_item"] for s in HANDS]
    check("reverse", "full", swaps, reversed_gear)
    for name, changes, gear in purchases(folder, owned):
        check(name, "full", changes, gear)
    write(out, rows)
    print(
        f"{len(rows)} snapshots, max absolute error {max(r['max_abs_error'] for r in rows)}"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "folder", "exe", "out"):
        p.add_argument(key, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
