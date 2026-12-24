"""Generate controlled Marksmanship traces from pinned Live SimC."""

import csv
from decimal import Decimal
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HIT = re.compile(
    r"^([0-9.]+) Player 'Marks' Action '[a-z_]+' \((\d+)\) hits Enemy 'Fluffy_Pillow' for ([0-9.]+) \w+ damage \((hit|crit)\)$",
    re.M,
)
SPEND = re.compile(
    r"^([0-9.]+) Player 'Marks' consumes ([0-9.]+) focus .*? \(([0-9.]+)\)$", re.M
)


def trace(sim, ilvl, rating, seconds, yards):
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "fight.json"
        log = subprocess.check_output(
            [
                sim,
                "tests/marks.simc",
                f"main_hand=rangercaptains_lethal_recurve,id=249288,ilevel={ilvl}",
                *[
                    f"gear_{stat}_rating={rating}"
                    for stat in ("crit", "haste", "mastery", "versatility")
                ],
                f"max_time={seconds}",
                f"distance={yards}",
                "debug=1",
                f"json2={report}",
            ],
            text=True,
        )
        doc = json.loads(report.read_text())
    p = doc["sim"]["players"][0]
    gear = p["gear"]["main_hand"]
    weapon = gear["gildra_weapon"]
    if (
        doc["git_revision"] != "18428cd"
        or weapon["speedSeconds"] != 3
        or not gear["gildra_no_item_effects"]
    ):
        raise ValueError("Unexpected revision or weapon")
    crit = p["collected_data"]["buffed_stats"]["stats"]["attack_crit"]
    hits = HIT.findall(log)
    spends = SPEND.findall(log)
    total = sum(float(a) for _, _, a, _ in hits)
    if abs(total / seconds - p["collected_data"]["dps"]["mean"]) > 1e-4 or not spends:
        raise ValueError("Incomplete trace")
    events = []
    for t, spell, amount, result in hits:
        expected = float(amount) * (1 + crit) / (2 if result == "crit" else 1)
        events.append((int(Decimal(t) * 1000), spell, expected))
    for t, cost, focus in spends:
        if float(cost) != 40:
            raise ValueError(cost)
        events.append((int(Decimal(t) * 1000), "focus", float(focus)))
    for event in sorted(events):
        yield (
            ilvl,
            gear["agility"],
            int(weapon["minDamage"] + weapon["maxDamage"]),
            rating,
            seconds,
            yards,
            *event,
        )


if __name__ == "__main__":
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow("ilevel agility weapon_sum rating seconds yards ms event amount".split())
    for ilvl in (258, 298):
        for case in [(100, 30, 40), (500, 60, 20), (1250, 90, 35), (2100, 45, 10)]:
            w.writerows(trace(sys.argv[1], ilvl, *case))
