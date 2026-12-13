"""Translate plain Forever dungeon items for the last three native gear slots."""

import math

from market_stats import market_components
from variants import Variant

# WoWSims proto/common.proto and ForeverSims items.rs at the pinned revisions.
MELEE = {
    1: "Axe",
    2: "Dagger",
    3: "Fist Weapon",
    4: "Mace",
    5: None,
    6: "Polearm",
    7: "Shield",
    8: "Staff",
    9: "Sword",
}
RANGED = {1: "Bow", 2: "Crossbow", 3: "Gun"}
HANDS = {
    1: ("Main Hand", ["main_hand"]),
    2: ("One-Hand", ["main_hand", "off_hand"]),
    3: ("Off Hand", ["off_hand"]),
    4: ("Two-Hand", ["main_hand"]),
}
ALLOWED = {
    "id",
    "name",
    "type",
    "icon",
    "quality",
    "qualityModifier",
    "phase",
    "reqLvl",
    "expansion",
    "unique",
    "sources",
    "weaponType",
    "rangedWeaponType",
    "handType",
    "weaponSpeed",
    "scalingOptions",
}
DAMAGE = {"weaponDamageMin", "weaponDamageMax", "unroundedDps"}


def translate(catalog, ident, engine, native_id):
    item = catalog.items[ident]
    if set(item) - ALLOWED or catalog.resolve({"id": ident})[0] != Variant(ident):
        raise ValueError("Additional item effects")
    s = item["scalingOptions"]["0"]
    if set(s) - DAMAGE - {"stats", "ilvl", "randPropPoints"}:
        raise ValueError("Additional scaling effects")
    if (
        item["type"] == 13
        and item.get("handType") in HANDS
        and item.get("weaponType") in MELEE
    ):
        sub = MELEE[item["weaponType"]]
        label, slots = HANDS[item["handType"]]
        if sub is None:
            label = "Held In Off-hand"
    elif item["type"] == 14 and item.get("rangedWeaponType") in RANGED:
        sub = RANGED[item["rangedWeaponType"]]
        label, slots = "Ranged", ["ranged"]
    else:
        raise ValueError("Unsupported slot type")
    stats = market_components(catalog.raw_stats(Variant(ident)), engine)
    row = {
        "id": native_id,
        "name": item["name"],
        "equipSlots": slots,
        "stats": stats,
        "effects": [],
        "slot": label,
        "subclass": sub,
    }
    if sub in (None, "Shield"):
        if (
            slots != ["off_hand"]
            or not stats
            or DAMAGE.intersection(s)
            or item.get("weaponSpeed")
        ):
            raise ValueError("Unverified off-hand")
        return row
    return with_damage(row, item)


def with_damage(row, item):
    s = item["scalingOptions"]["0"]
    if (
        not all(
            type(v) in (float, int) and math.isfinite(v) and v > 0
            for v in [item.get("weaponSpeed"), *(s.get(k) for k in DAMAGE)]
        )
        or s["weaponDamageMin"] > s["weaponDamageMax"]
    ):
        raise ValueError("Missing or invalid combat parameters")
    return dict(
        row,
        weaponSpeed=item["weaponSpeed"],
        weaponDamageMin=s["weaponDamageMin"],
        weaponDamageMax=s["weaponDamageMax"],
    )


def require_baseline(spec, gear):
    # With a missing primary the engine may promote the off-hand into BOTH
    # slots. Other presets silently synthesize damage for missing inputs.
    if not gear.get("main_hand") or (
        spec == "hunter-marksmanship" and not gear.get("ranged")
    ):
        raise ValueError("Unverified empty native baseline")
