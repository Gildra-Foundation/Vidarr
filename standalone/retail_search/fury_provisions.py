"""M75. Validate the four default provisions of the level-90 M52 dwarf Slayer.

Run `python3 -m retail_search.fury_provisions "$W" "$W/m75/provisions.json"`
after M73. This reads local tables, queries the pinned spell data and checks
the existing reports. No combat runs or DPS calibration are involved.
"""

import argparse
import json
from math import isclose, trunc
from pathlib import Path
import re
from struct import pack, unpack
import subprocess

from .fury_build import Native
from .fury_confirm import settings
from .fury_passive_reference import DEFAULT, cases, extract, N
from .market_equipment import BUILDS
from .market_set_spells import scaling


def one(text, pattern):
    (value,) = re.findall(pattern, text, re.MULTILINE)
    return value


def query(binary, level, spells):
    arg = "|".join(f"spell.id={s}" for s in spells)
    data = subprocess.check_output(
        [binary, "threads=1", f"spell_query={arg}@{level}"], text=True, timeout=30
    )
    if BUILDS[0] + " Live" not in data or "18428cd" not in data:
        raise ValueError("unexpected SimC revision")
    blocks = {
        int(re.search(r"id=(\d+)", block)[1]): block
        for block in data.split("Name             : ")[1:]
    }
    if set(blocks) != set(spells):
        raise ValueError("unexpected spell list")
    return blocks


def derive(binary):
    engine = binary.parent
    dbc = engine / "dbc/generated"

    def source(name):
        return (engine / name).read_text()

    warrior = source("class_modules/sc_warrior.cpp")
    food = source("player/unique_gear_midnight.cpp")
    if (
        any(f'"{name}"' not in warrior for name in DEFAULT)
        or "1259658, consumables::primary_food( 1232585, STAT_STR_AGI_INT, 2 )"
        not in food
        or "food_coeff_spell_id = 1219179;" not in food
    ):
        raise ValueError("unexpected warrior defaults or food driver")
    fury = source("class_modules/apl/apl_warrior.cpp").split("void arms(", 1)[0]
    condition = re.search(r'default_->add_action\( "potion,if=([^"]+)"', fury)[1]

    # Crafting quality 2 uses item level and trinket CR, even for the flask.
    level = 295
    player_budget = scaling(engine.parent)[89]
    points = (dbc / "rand_prop_points.inc").read_text()
    row = one(points, rf"^  \{{ +{level},(.*)$")
    uncommon = re.findall(r"\{ ([\d.]+)f,", row)
    if len(uncommon) != 3 or len(set(uncommon)) != 1:
        raise ValueError("ambiguous item budget")
    budget = unpack("f", pack("f", float(uncommon[-1])))[0]
    table = (
        (dbc / "sc_scale_data.inc")
        .read_text()
        .split("__combat_ratings_mult_by_ilvl", 1)[1]
    )
    trinket = table.split("// Trinket Multiplier", 1)[1].split("}", 1)[0]
    cr = float(re.findall(r"[\d.]+(?=,)", re.sub("//.*", "", trinket))[level - 1])
    epsilon = float(one(source("buff/buff.hpp"), r"stat_fp_epsilon = ([\d.e-]+);"))
    spells = query(binary, 90, [1219179, 1264426]) | query(
        binary, level, [1235108, 1236616]
    )
    inputs = dict(
        player_scale=player_budget,
        item_level=level,
        item_budget=budget,
        trinket_cr=cr,
        epsilon=epsilon,
    )

    def amount(name, spell, index, label, factor):
        block = spells[spell]
        line = one(block, rf"^#{index} \(id=\d+\).*\n([^\n]+)")
        if label not in line or ("Scales with Casting Item's Level (354)" in block) != (
            spell in (1235108, 1236616)
        ):
            raise ValueError("unexpected stat or scale")
        scaled, coefficient = map(
            float, one(line, r"Scaled Value: ([\d.]+) \(coefficient=([\d.]+)\)")
        )
        value = factor * coefficient
        if not isclose(value, scaled, abs_tol=1e-4):
            raise ValueError(f"{name} data disagree")
        inputs[name] = dict(spell=spell, index=index, coefficient=coefficient)
        return trunc(max(1, abs(value)) + epsilon)

    return dict(
        version=1,
        build=BUILDS[0],
        spec=72,
        level=90,
        race="dwarf",
        food_strength=amount("food", 1219179, 2, "Target: Self", player_budget),
        augmentation_strength=amount(
            "augmentation", 1264426, 1, "Stat: StrAgiInt", player_budget
        ),
        flask_mastery_rating=amount(
            "flask", 1235108, 1, "Rating: Mastery", budget * cr
        ),
        potion_strength=amount("potion", 1236616, 1, "Stat: StrAgiInt", budget),
        potion_duration_ms=1000
        * int(one(spells[1236616], r"^Duration +: (\d+) seconds")),
        potion_cooldown_ms=1000
        * int(one(spells[1236616], r"^Category Cooldown: (\d+) seconds")),
        potion_condition=condition,
        inputs=inputs,
        sources=[
            "18428cd:engine/class_modules/sc_warrior.cpp:8687-8780",
            "engine/class_modules/apl/apl_warrior.cpp:42,58",
            "engine/player/consumable.cpp:473-492,613,753-770,917-936",
            "engine/player/unique_gear_midnight.cpp:73,114-140,5905",
            "engine/dbc/spell_data.cpp:316-415",
            "engine/dbc/sc_item_data.cpp:1169-1189,1778-1819",
            "engine/buff/buff.cpp:3400-3444,3603-3620",
            "engine/buff/buff.hpp:494",
            "engine/dbc/generated/sc_scale_data.inc:337,1902",
            "engine/dbc/generated/rand_prop_points.inc:297",
        ],
    )


def validate(root, result):
    # Reuse the two full-raid samples per market loadout without calling the
    # fight runner. The precombat snapshot excludes the potion.
    expected = {case["haste"]: case for case in cases(root)}
    args = settings(root)[2]
    snapshots = {}
    fields = ("crit_rating", "haste_rating", "mastery_rating", "versatility_rating")
    for path in (root / "m73/passive-reports").glob("*.json"):
        report = json.loads(path.read_bytes())
        (actor,) = report["sim"]["players"]
        buffs = {b["name"]: b for b in actor["buffs_constant"] + actor["buffs"]}
        if "skyfury" not in buffs:
            continue
        base = actor["collected_data"]["buffed_stats"]
        stats = base["stats"]
        key = stats["haste_rating"]
        mode = "raid" if actor["food"] == "disabled" else "native"
        extract(expected[key], mode, args, report)
        if actor["race"] != result["race"] or (key, mode) in snapshots:
            raise ValueError("unexpected race or duplicate report")
        # M52 has Battle Shout (player.cpp:5131) and Battlefield Commander
        # (sc_warrior.cpp:9315). Only the snapshot truncates AP (snapshot_stats.cpp:132).
        power = base["attribute"]["strength"] * (1.05 * 1.03)
        if stats["attack_power"] != trunc(power):
            raise ValueError("unexpected static attack power")
        snapshots[key, mode] = base
        if mode == "raid":
            continue
        for name, ident in (
            ("lights_potential", 241308),
            ("flask_of_the_magisters", 241322),
        ):
            if buffs[name]["item"] != {
                "id": ident,
                "ilevel": result["inputs"]["item_level"],
            }:
                raise ValueError("unexpected crafted consumable")
        potion = buffs["lights_potential"]
        sequence = actor["collected_data"]["action_sequence"]
        (action,) = (s for s in actor["stats"] if s["name"] == "potion")
        if (
            potion["duration"] * 1000 != result["potion_duration_ms"]
            or action["num_executes"]["sum"] != N
            or [(s["name"], s["time"]) for s in sequence[2:4]]
            != [("recklessness", 0), ("potion", 0)]
        ):
            raise ValueError("unexpected potion timing")
    if len(snapshots) != 2 * len(expected):
        raise ValueError("missing M73 paired reports")
    leaders = set()
    for key in expected:
        raid, native = (snapshots[key, mode] for mode in ("raid", "native"))
        leaders.add(max(fields, key=raid["stats"].get))
        delta = [native["stats"][field] - raid["stats"][field] for field in fields]
        # Both raw strength additions are subject to the 5% plate bonus.
        strength = 1.05 * (result["food_strength"] + result["augmentation_strength"])
        if (
            delta != [0, 0, result["flask_mastery_rating"], 0]
            or abs(
                native["attribute"]["strength"]
                - raid["attribute"]["strength"]
                - strength
            )
            >= 1
        ):
            raise ValueError("unexpected passive stats")
    if len(leaders) < 2:
        raise ValueError("need different leading secondary ratings")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("output", type=Path)
    args = p.parse_args()
    binary = Native.ENCHANTS.executable(args.root)
    Native.ENCHANTS.verify(binary)
    result = derive(binary)
    validate(args.root, result)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
