"""Read precombat Live stats at and around the secondary DR breakpoints."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from source import REVISION, LEVEL

KEYS = ("crit", "haste", "mastery", "versatility", "leech")
EXPECTED = (
    "attack_crit",
    "spell_crit",
    "haste_pct",
    "spell_haste",
    "mastery_value",
    "damage_versatility",
    "heal_versatility",
    "mitigation_versatility",
    "leech_pct",
)


def probe(sim, race, values):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "stats.json"
        subprocess.run(
            [
                sim,
                "tests/rage.simc",
                "actions.precombat=snapshot_stats",
                f"race={race}",
                "debug=0",
                "iterations=3",
                "max_time=1",
                *(
                    f"gear_{key}_rating={n}"
                    for key, n in zip(KEYS, values, strict=True)
                ),
                f"json2={path}",
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        doc = json.loads(path.read_text())
    p = doc["sim"]["players"][0]
    stats = p["collected_data"]["buffed_stats"]["stats"]
    if doc["git_revision"] != REVISION or p["race"] != race or p["level"] != LEVEL:
        raise ValueError("Wrong profile or version")
    return [race, *values, *(stats[k] for k in EXPECTED)]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["race", *KEYS, *EXPECTED])
    for race in ("orc", "human"):
        for i, pct in enumerate((30, 40, 50, 60, 80, 100)):
            for delta in (-1, 0, 1):
                values = [pct * unit + delta for unit in (46, 44, 46, 54)]
                values.append((690, 1035, 1380, 1725, 2070, 6900)[i] + delta)
                writer.writerow(probe(sys.argv[1], race, values))
        writer.writerow(probe(sys.argv[1], race, [25, 75, 125, 175, 25]))
