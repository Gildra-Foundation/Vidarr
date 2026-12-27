"""M104. Matched Hunt controls on exact market purchases and the archived Slayer."""

import argparse
import json
from pathlib import Path
import re
from math import trunc, isclose
from struct import pack, unpack

from .fury_build import Native
from .fury_provisions import query, one
from .fury90_screen import profile, changes, execute, result
from .fury90_native import args

SEED = 301901
DECK = "=,id=245829,source=local,bonus_id=13669"
JEWELRY = (
    "finger1=,id=272150,bonus_id=12850/13668,gem_id=240915,enchant_id=7968",
    "finger2=,id=251194,bonus_id=6652/12699/12833/13439/13668,gem_id=240983,enchant_id=7968",
    "neck=,id=273781,bonus_id=6652/12699/12834/13439/13668,gem_id=240867",
)
OPTIONS = {
    "raid": [],
    "off": [
        "override.spell_data=spell.1252457.rppm=0",
        "override.spell_data=spell.1252457.proc_chance=0",
    ],
    "beast": ["midnight.darkmoon_hunt_race=beast"],
    "humanoid": ["midnight.darkmoon_hunt_race=humanoid"],
}


WRIST = "wrist=gildra_candidate,id=237923,source=local,context=13,content_tuning=3615,crafted_stats=49/36,bonus_id=12249/12248/4785/12497/8793/12667"


def derive(binary):
    engine = binary.parent
    dbc = engine / "dbc/generated"
    blocks = query(binary, 220, [1245050, 1252457, 1252487, 1252488])
    budget = unpack(
        "f",
        pack(
            "f",
            float(
                one(
                    (dbc / "rand_prop_points.inc").read_text(),
                    r"^  \{ +220, [^{]+\{ ([\d.]+)f,",
                )
            ),
        ),
    )[0]
    table = (
        (dbc / "sc_scale_data.inc")
        .read_text()
        .split("__combat_ratings_mult_by_ilvl", 1)[1]
        .split("// Trinket Multiplier", 1)[1]
        .split("}", 1)[0]
    )
    cr = float(re.findall(r"[\d.]+(?=,)", re.sub("//.*", "", table))[219])
    scaled, coefficient = map(
        float, one(blocks[1245050], r"Scaled Value: ([\d.]+) \(coefficient=([\d.]+)\)")
    )
    value = budget * cr * coefficient
    if (
        (cr, coefficient) != (1.243891307, 0.909298)
        or trunc(value + 0.001) != 140
        or not isclose(value, scaled, abs_tol=0.00005)
    ):
        raise ValueError("unexpected level-220 amount")
    for ident, tokens in {
        1245050: ("Secondary Rating (-7)", "Trigger Spell: 1252457", "id=1245921"),
        1252457: ("Real PPM         : 4\n", "Yellow Melee", "Periodic"),
        1252487: ("15 seconds", "Rating: Crit"),
        1252488: ("15 seconds", "Rating: Mastery"),
    }.items():
        if not all(token in blocks[ident] for token in tokens):
            raise ValueError("unexpected Hunt spell")
    return value


def cases():
    yield "equipped", (), "raid", 2000
    for slot in ("trinket1", "trinket2"):
        cmd = slot + DECK
        yield slot, (cmd,), "raid", 2000
        yield slot + "_off", (cmd,), "off", 2000
        yield slot + "_gems", (*JEWELRY, cmd), "raid", 2000
    yield "audit_wrist", ("trinket1" + DECK, WRIST), "raid", 2000
    yield "audit_wrist_off", ("trinket1" + DECK, WRIST), "off", 2000
    for race in ("beast", "humanoid"):
        yield race, ("trinket2" + DECK,), race, 1000


def validate(item):
    if (
        item["id"],
        item["ilevel"],
        item["set_id"],
        item["gildra_no_item_effects"],
        item["gildra_item_spells_v1"],
        item["gildra_item_handlers_v1"],
        item["gildra_applied_stats_v1"],
    ) != (
        245829,
        220,
        0,
        False,
        [1245050, 1, 0, -1, -1],
        [1252457, 0, 0, 0],
        [62] + [0] * 45,
    ):
        raise ValueError("unexpected Hunt item, stats or handler")


def simulate(root, out):
    binary = Native.ENCHANTS.executable(root.resolve())
    Native.ENCHANTS.verify(binary)
    derive(binary)
    out.mkdir(parents=True, exist_ok=False)
    lines, equipped, consumes = profile()
    talents = next(
        line.split("=", 1)[1] for line in lines if line.startswith("talents=")
    )
    original = None
    for name, commands, mode, n in cases():
        requested = changes(commands, equipped) if commands else equipped
        text = [requested.get(x.split("=", 1)[0], x) for x in lines]
        settings = dict(
            iterations=n + 1,
            threads=1,
            max_time=120,
            vary_combat_length=0,
            fixed_time=True,
            desired_targets=1,
            optimal_raid=1,
            fight_style="Patchwerk",
            deterministic=0,
            target_error=0,
        )
        with execute(binary, out, text + args(n, SEED) + OPTIONS[mode], False) as path:
            data = json.loads((path / "report.json").read_bytes())
            score = result(data, settings, talents, consumes, requested, original, SEED)
            actor = data["sim"]["players"][0]
            if commands:
                validate(
                    actor["gear"][
                        next(c.split("=")[0] for c in commands if c.endswith(DECK))
                    ]
                )
            else:
                original = actor["gear"]
            (path / "report.json").rename(out / f"{name}.json")
            print(name, score["dps"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    arguments = parser.parse_args()
    simulate(arguments.root, arguments.out)
