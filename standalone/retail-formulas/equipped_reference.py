"""Export static applied item fields separately from unbuffed SimC checks."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from source import REVISION, LEVEL

# Offsets relative to STAT_STRENGTH in gildra_applied_stats_v1.
FIELDS = {
    "strength": 0,
    "crit": 27,
    "haste": 28,
    "mastery": 29,
    "versatility": 30,
    "armor": 36,
    "bonus_armor": 37,
}
SLOTS = "head shoulders chest wrists hands waist legs feet back neck finger1 finger2 trinket1 trinket2 main_hand off_hand".split()


def snapshot(sim, profile, *, overrides=()):
    path = Path("../fury-poc/inputs") / (profile + ".simc")
    with tempfile.TemporaryDirectory() as root:
        output = Path(root) / "snapshot.json"
        subprocess.run(
            [
                sim,
                str(path),
                *overrides,
                "iterations=2",
                "max_time=1",
                "threads=1",
                "optimal_raid=0",
                "food=disabled",
                "flask=disabled",
                "potion=disabled",
                "augmentation=disabled",
                "actions.precombat=snapshot_stats",
                "actions=wait,sec=1",
                "json2=" + str(output),
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        doc = json.loads(output.read_text())
    (p,) = doc["sim"]["players"]
    if (
        doc["git_revision"] != REVISION
        or p["level"] != LEVEL
        or set(p["gear"]) != set(SLOTS)
    ):
        raise ValueError(profile)
    return p


def collect(sim, profile):
    p = snapshot(sim, profile)
    rows = []
    for slot in SLOTS:
        g = p["gear"][slot]
        values = g["gildra_applied_stats_v1"]
        if (
            len(values) != 46
            or g["unknown_bonus_count"]
            or g["gildra_metadata_version"] != 2
        ):
            raise ValueError(slot)
        rows.append(
            dict(
                profile=profile,
                slot=slot,
                id=g["id"],
                level=g["ilevel"],
                plate=int(g["item_class"] == 4 and g["item_subclass"] == 4),
                set_id=g["set_id"],
                effects=int(not g["gildra_no_item_effects"]),
                **{key: values[i] for key, i in FIELDS.items()},
                encoded=g["encoded_item"]
            )
        )
    buffed = p["collected_data"]["buffed_stats"]
    stats = buffed["stats"]
    reference = dict(
        profile=profile,
        race=p["race"],
        strength=buffed["attribute"]["strength"],
        **{
            k: stats[k]
            for k in (
                "armor",
                "attack_power",
                "crit_rating",
                "haste_rating",
                "mastery_rating",
                "versatility_rating",
                "attack_crit",
                "attack_haste",
                "mastery_value",
                "damage_versatility",
            )
        }
    )
    return rows, reference


def write(path, rows):
    with path.open("w") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    items = []
    checks = []
    for profile in ("MID1", "MID2"):
        gear, check = collect(sys.argv[1], profile)
        items.extend(gear)
        checks.append(check)
    write(Path("tests/equipped_items.csv"), items)
    write(Path("tests/equipped_checks.csv"), checks)
