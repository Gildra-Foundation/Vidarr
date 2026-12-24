"""First direct spell on MID2 equipment, stripped of talent and APL overrides."""

import csv
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
from pathlib import Path
import re
import subprocess
import tempfile
import source
from stock_items import SLOTS
from stock_swaps import NECK

PROFILES = (
    "MID2_Mage_Fire",
    "MID2_Mage_Fire_Frostfire",
    "MID2_Priest_Shadow",
    "MID2_Priest_Shadow_Archon",
)
OUTPUT = Path("tests/caster.tsv")


def ms(value):
    return int(Decimal(value) * 1000)


def sample(sim, root, profile, swap, yards, seed):
    mage = profile.startswith("MID2_Mage")
    cls, action, spell, race = (
        ("mage", "fireball", 133, "dwarf")
        if mage
        else ("priest", "mind_blast", 8092, "void_elf")
    )
    lines = (root / "profiles/MID2" / (profile + ".simc")).read_text().splitlines()
    options = [s for s in lines if s.split("=")[0] in SLOTS + ["race", "spec", "level"]]
    if swap:
        options = ["neck=" + NECK if s.startswith("neck=") else s for s in options]
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "cast.json"
        log = subprocess.run(
            [
                sim,
                cls + "=Probe",
                *options,
                "food=disabled",
                "potion=disabled",
                "flask=disabled",
                "augmentation=disabled",
                "temporary_enchant=disabled",
                "actions.precombat=snapshot_stats",
                "actions=" + action,
                f"distance={yards}",
                "max_time=12",
                "iterations=1",
                "fixed_time=1",
                "vary_combat_length=0",
                "threads=1",
                f"seed={seed}",
                "optimal_raid=0",
                "queue_lag=0",
                "debug=1",
                "json2=" + str(report),
            ],
            text=True,
            capture_output=True,
            check=True,
        ).stdout
        doc = json.loads(report.read_text())
    actor = doc["sim"]["players"][0]
    if (
        doc["git_revision"] != source.REVISION
        or actor["race"] != race
        or doc["sim"]["options"]["seed"] != seed
        or actor["level"] != 90
        or (swap and actor["gear"]["neck"]["encoded_item"] != NECK)
    ):
        raise ValueError("Wrong source or profile")
    stats = actor["collected_data"]["buffed_stats"]
    key = re.escape(f"Player 'Probe' Action '{action}' ({spell})")

    def first(pattern):
        found = re.search(pattern, log, re.M)
        if not found:
            raise ValueError((profile, seed, pattern))
        return found

    cast = first(
        r"^0\.000 New Action Execute Event: " + key + r" time_to_execute=([\d.]+)"
    )[1]
    gcd = first(r"^0\.000 " + key + r" starting spell_cast_speed GCD for ([\d.]+)")[1]
    impact = first(
        r"^([\d.]+) "
        + key
        + r" hits Enemy 'Fluffy_Pillow' for ([\d.]+) \w+ damage \((hit|crit)\)"
    )
    cd = gain = 0
    if not mage:
        cd = ms(first(r"starts cooldown mind_blast with duration ([\d.]+)")[1])
        gain = float(first(r"Probe gains ([\d.]+) .*? insanity from mind_blast")[1])
    return [
        profile,
        int(swap),
        yards,
        seed,
        spell,
        stats["attribute"]["intellect"],
        *[
            stats["stats"][k]
            for k in (
                "spell_power",
                "spell_cast_speed",
                "spell_crit",
                "damage_versatility",
            )
        ],
        ms(cast),
        ms(gcd),
        ms(impact[1]),
        cd,
        gain,
        impact[3],
        impact[2],
    ]


def capture(sim, root):
    cases = [
        (p, swap, yards, seed)
        for p in PROFILES
        for swap in (False, True)
        for yards in (10, 30, 40)
        for seed in (range(1, 33) if yards == 30 else [3])
    ]
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda args: sample(sim, root, *args), cases))
    with OUTPUT.open("w") as out:
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        writer.writerow(
            "profile swap yards seed spell intellect sp speed crit vers cast gcd impact cooldown insanity result damage".split()
        )
        writer.writerows(rows)


if __name__ == "__main__":
    import sys

    capture(sys.argv[1], Path(sys.argv[2]))
