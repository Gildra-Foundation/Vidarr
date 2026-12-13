"""Measure the Holy priest PvE spell inputs from the pinned live SimulationCraft build."""

import argparse
import json
import re
import subprocess
from pathlib import Path

BUILD = "12.1.7.71319"
ENGINE = "2353129"
# Values here are reviewed independently of the TypeScript spell book.
EXPECTED = {
    "17": dict(coefficient=4.638, mana=3.1, cooldown=7.5, duration=15),
    "2060": dict(coefficient=9.72861, mana=2.28, cast=2.5),
    "2061": dict(coefficient=6.82, mana=2.61, cast=1.5),
    "2050": dict(coefficient=21.4493, mana=2.375, reduction=6, cooldown=60, charges=1),
    "1250581": dict(coefficient=3.2174, others=4),
    "596": dict(coefficient=5.78742, mana=4.347, cast=2.5, targets=5),
    "393870": dict(flashBonus=15),
    "1246517": dict(serenityBonus=10, splashPercent=15),
    "1247131": dict(prayerCost=-15),
    "1247166": dict(flashCost=-15),
    "1250562": dict(serenityCrit=10),
    "1250565": dict(criticalIncrease=20, criticalBase=200),
}


def capture(binary):
    rows = {}
    for sid, expected in EXPECTED.items():
        text = subprocess.check_output([binary, "spell_query=spell.id=" + sid], text=True, timeout=30)
        if f"{BUILD} Live" not in text or f"git build HEAD {ENGINE}" not in text or f"(id={sid})" not in text:
            raise ValueError(f"Incorrect source for {sid}")

        def field(pattern):
            match = re.search(pattern, text, re.MULTILINE)
            if not match:
                raise ValueError(f"Missing field for {sid}: {pattern}")
            return float(match[1])

        row = {}
        for key in expected:
            patterns = {
                "coefficient": r" SP Coefficient: ([\d.]+) ",
                "mana": r"^Resource +: ([\d.]+)% Base Mana .*" +
                        (r"w/ Holy Priest " if sid in ("17", "2061") else "$"),
                "cast": r"^Cast Time +: ([\d.]+) seconds",
                "charges": r"^Charges +: (\d+) ",
                "cooldown": r"^Charges +: 1 \(([\d.]+) seconds cooldown" if sid == "2050"
                            else r"^Cooldown +: ([\d.]+) seconds",
                "duration": r"^Duration +: ([\d.]+) seconds",
            }
            if key in patterns:
                row[key] = field(patterns[key])
            else:
                index = {"reduction": 2, "others": 2, "targets": 3, "serenityBonus": 2,
                         "splashPercent": 3, "criticalBase": 2}.get(key, 1)
                row[key] = field(rf"^#{index} .*\n +Base Value: (-?[\d.]+) ")
        if row != expected:
            raise ValueError(f"Review spell {sid} before using new values")
        rows[sid] = row
    return dict(build=BUILD, engine=ENGINE, spells=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("simc", type=Path)
    print(json.dumps(capture(parser.parse_args().simc), indent=2))
