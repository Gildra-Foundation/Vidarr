"""Generate anonymous Armory transport controls from the M16 Live donors."""

from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SLOTS = {
    "finger1": "finger_1",
    "finger2": "finger_2",
    "trinket1": "trinket_1",
    "trinket2": "trinket_2",
    "wrists": "wrist",
    "shoulders": "shoulder",
    **{
        s: s
        for s in "main_hand off_hand neck back waist legs hands feet head chest".split()
    },
}
RACES = {
    "tauren": 6,
    "dwarf": 3,
    "orc": 2,
    "human": 1,
    "night_elf": 4,
    "dracthyr": 70,
    "mechagnome": 37,
    "blood_elf": 10,
    "void_elf": 29,
    "troll": 8,
}


# On 18428cd the starter export grants node 82241 to 105, but its
# import rejects entry 103320. This synthetic control omits the grant
# (bits 428..429 = 10 -> 0). Never rewrite a character's loadout.
DRUID_CONTROL = "CkGAAAAAAAAAAAAAAAAAAAAAAMjZmxYGjZMLDGGbMLjZAAAAAAAAAAwC0sMzYamBY2MzMzwwMAAAAAMgBMzAAQAAAgAAzMYmZzgmBAAAMA"


def equipment(lines):
    # These are fresh synthetic items, without the donor's enhancements or overrides.
    for line in lines:
        slot, _, value = line.partition("=")
        if slot not in SLOTS:
            continue
        info = dict(x.split("=", 1) for x in value.split(",")[1:] if "=" in x)
        if "id" not in info:
            continue
        item = {"slot": {"type": SLOTS[slot].upper()}, "item": {"id": int(info["id"])}}
        if "bonus_id" in info:
            item["bonus_list"] = [int(i) for i in info["bonus_id"].split("/")]
        yield item


def controls(profiles):
    manifest = json.loads(
        (ROOT / "retail-formulas/tests/modes_single.json").read_text()
    )
    themes = (ROOT.parent / "apps/web/lib/talentSpecThemes.ts").read_text()
    for spec, row in manifest["results"].items():
        if row["status"] != "measured":
            continue
        name = row["profile"]
        donor = (
            manifest["starter"]["donors"][name[8:-5]]
            if name.startswith("starter_")
            else row
        )
        name = donor["profile"]
        raw = (profiles / name[:4] / name).read_bytes()
        if sha256(raw).hexdigest() != donor["sha256"]:
            raise ValueError(f"Unpinned profile {name}")
        lines = raw.decode().splitlines()
        race = next(l[5:] for l in lines if l.startswith("race=")).lower()
        slug, cls = re.search(
            'slug:"([^"]+)",specId:' + spec + ",classId:([0-9]+)", themes
        ).groups()
        yield dict(
            spec=slug,
            id=int(spec),
            classId=int(cls),
            race=RACES[race],
            talents=DRUID_CONTROL if spec == "105" else row["control"]["talents"],
            equipment=list(equipment(lines)),
        )


if __name__ == "__main__":
    print(json.dumps(list(controls(Path(sys.argv[1])))))
