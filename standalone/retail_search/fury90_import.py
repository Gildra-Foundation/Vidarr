"""Reconstruct the archived level-90 Slayer from public game fields only."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

ARCHIVE = Path(__file__).resolve().parents[2] / "reports" / "2026-11-16"
BATCH = "simc-batch-comparison/"
SNAPSHOT = "auction-live-enhanced-performance/prepared-neck100-v3-lvl90.json"
FILES = {
    SNAPSHOT: "3a5387b772e6bed9e276674824f01d02f19a651cf4397c601d75e9f3317adfa1",
    BATCH
    + "specializations.json": "78dcf1ea031f7dfc88b6dd0ee9942086d52e5b6a10fe87194a9ddc9e93411438",
    BATCH
    + "v0-750.json": "0d97af36dc4d981d5333c176c8e1e0b818b52ba61fbeb953104ad81bf6640586",
    BATCH
    + "v1-3000.json": "5a2bdfeb0f1a3f99e513f70dfbbbc4e68005d5ff43f6234644dbaa1a2acf2b68",
}
SLOTS = {
    "HEAD": "head",
    "NECK": "neck",
    "SHOULDER": "shoulders",
    "CHEST": "chest",
    "WAIST": "waist",
    "LEGS": "legs",
    "FEET": "feet",
    "WRIST": "wrists",
    "HANDS": "hands",
    "FINGER_1": "finger1",
    "FINGER_2": "finger2",
    "TRINKET_1": "trinket1",
    "TRINKET_2": "trinket2",
    "BACK": "back",
    "MAIN_HAND": "main_hand",
    "OFF_HAND": "off_hand",
}
CONSUMES = ("potion", "flask", "food", "augmentation", "temporary_enchant")


def read(name):
    raw = (ARCHIVE / name).read_bytes()
    if sha256(raw).hexdigest() != FILES[name]:
        raise ValueError("archive fingerprint changed")
    return json.loads(raw)


def options(slot, item):
    bonuses = "/".join(map(str, sorted(item["bonus_list"])))
    value = f',id={item["item"]["id"]},bonus_id={bonuses}'
    enchants = [
        (v["enchantment_slot"]["type"], v["enchantment_id"])
        for v in item.get("enchantments", [])
    ]
    if enchants != ([("PERMANENT", 7983)] if slot == "off_hand" else []):
        raise ValueError("unexpected enchantment")
    for socket in item.get("sockets", []):
        if (
            set(socket) != {"socket_type"}
            or socket["socket_type"]["type"] != "PRISMATIC"
        ):
            raise ValueError("unverified socket")
    return value + (",enchant_id=7983" if enchants else "")


def verify_actor(player, talents):
    if (
        player["race"],
        player["level"],
        player["specialization"],
        player["talents"],
    ) != ("maghar_orc", 90, "Fury Warrior", talents):
        raise ValueError("unmatched Slayer build")


def extract(snapshot, trees, reports):
    specs = snapshot["specializations"]
    if (
        specs["specializations"] != trees["specializations"]
        or snapshot["specId"] != specs["active_specialization"]["id"]
        or trees["active_specialization"]["id"] != 72
        or specs["active_hero_talent_tree"]["id"] != 60
    ):
        raise ValueError("mismatched archived trees")
    (build,) = [
        t
        for spec in specs["specializations"]
        if spec["specialization"]["id"] == 72
        for t in spec["loadouts"]
        if t.get("is_active")
    ]
    talents = build["talent_loadout_code"]
    if (
        talents != snapshot["activeTalentLoadout"]
        or build["selected_hero_talent_tree"]["id"] != 60
        or snapshot["specId"] != 72
    ):
        raise ValueError("unexpected active talents")
    items = {}
    for item in snapshot["equipment"]["equipped_items"]:
        key = item["slot"]["type"]
        if key == "TABARD":
            continue
        if key not in SLOTS or SLOTS[key] in items:
            raise ValueError("unexpected equipment slot")
        items[SLOTS[key]] = item
    if set(items) != set(SLOTS.values()):
        raise ValueError("missing equipped pieces")
    # The archived SimC jobs replaced the neck. Only the Armory snapshot
    # supplies the original neck. The generated label is constant.
    lines = [
        'warrior="ArchiveSlayer"',
        "spec=fury",
        "level=90",
        "race=maghar_orc",
        "role=attack",
        "talents=" + talents,
    ]
    gear = {slot: options(slot, item) for slot, item in items.items()}
    lines += [slot + "=" + value for slot, value in gear.items()]
    first, second = reports
    controls = []
    for report in (first, second):
        if report["git_revision"] != "18428cd":
            raise ValueError("wrong archive revision")
        (p,) = report["sim"]["players"]
        verify_actor(p, talents)
        controls.append(p)
        for slot, value in gear.items():
            if slot == "neck":
                continue
            entry = p["gear"][slot]
            expected = value.replace(
                ",enchant_id=7983", ",enchant=enchant_weapon__berserkers_rage_2"
            )
            if (
                not entry["encoded_item"].endswith(expected)
                or entry["id"] != items[slot]["item"]["id"]
                or entry["ilevel"] != items[slot]["level"]["value"]
            ):
                raise ValueError(
                    "unmatched gear outside the archived neck substitution"
                )
    a, b = controls
    if (
        {slot for slot in a["gear"] if a["gear"][slot] != b["gear"][slot]} != {"neck"}
        or len(
            {p["gear"]["neck"]["id"] for p in controls} | {items["neck"]["item"]["id"]}
        )
        != 3
        or any(a[k] != b[k] for k in CONSUMES)
    ):
        raise ValueError("inconsistent historical checks")
    return "\n".join(lines) + "\n", items, {k: a[k] for k in CONSUMES}


def archive():
    return extract(
        read(SNAPSHOT),
        read(BATCH + "specializations.json"),
        [read(BATCH + name) for name in ("v0-750.json", "v1-3000.json")],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    folder.mkdir(parents=True, exist_ok=True)
    profile, _, _ = archive()
    (folder / "archived.simc").write_text(profile)
    print("profile SHA-256", sha256(profile.encode()).hexdigest())


if __name__ == "__main__":
    main()
