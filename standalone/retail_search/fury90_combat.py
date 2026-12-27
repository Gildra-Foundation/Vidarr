"""Static combat inputs for the verified archived Slayer. No SimC scores."""

from .fury90_import import SLOTS, archive
from .fury90_jade import evidence, ARMORY
from .fury_slot_combat import HANDS, Item, OIL, encode

# Slots with non-static effects. These hosts use their individual item levels,
# including one level-independent enchant on the off hand.
HOSTS = {
    "TRINKET_1": (270165, 321, 1292065),
    "TRINKET_2": (270173, 318, 1291728),
    "MAIN_HAND": (268213, 334, 1291718),
    "OFF_HAND": (268214, 321, None),
}


def equipped(items, *, armory=True):
    jade = evidence(items)
    gear = {}
    if set(items) != set(SLOTS.values()):
        raise ValueError("missing archived slots")
    for slot, label in SLOTS.items():
        raw = items[label]
        ident = raw["item"]["id"]
        effects = [s["spell"]["id"] for s in raw.get("spells", [])]
        enchants = [e["enchantment_id"] for e in raw.get("enchantments", [])]
        if slot in HOSTS:
            item, level, spell = HOSTS[slot]
            if (ident, raw["level"]["value"]) != (item, level):
                raise ValueError("incorrect effect host")
        else:
            spell = None
        if effects != ([spell] if spell else []) or enchants != (
            [7983] if slot == "OFF_HAND" else []
        ):
            raise ValueError("unexpected retained effects")
        stats = {
            x["type"]["type"]: x["value"]
            for x in raw["stats"]
            if not x.get("is_negated")
        }
        ratings = tuple(stats.get(key, 0) for key in ARMORY)
        if label in jade:
            if list(ratings) != jade[label]["armory"]:
                raise ValueError("unmatched tier allocation")
            if not armory:
                ratings = tuple(jade[label]["simc"])
        weapon = ()
        if slot in HANDS:
            w = raw["weapon"]
            values = w["damage"]
            weapon = (
                w["dps"]["value"],
                w["attack_speed"]["value"],
                (values["min_value"] + values["max_value"]) / 2,
            )
            ratings = tuple(v + (OIL if k < 2 else 0) for k, v in enumerate(ratings))
        gear[slot] = Item(
            ident,
            stats.get("STRENGTH", 0),
            ratings,
            raw.get("armor", {}).get("value", 0),
            weapon,
        )
    return gear


def control(*, armory=True):
    profile, items, _ = archive()
    return profile, equipped(items, armory=armory)


def line(owned, replacements, *, keeper=True):
    """Call only after compatibility and effect checks on incoming hosts."""
    gear = owned.copy()
    for slot, item in replacements.items():
        if slot not in gear or bool(item.weapon) != (slot in HANDS):
            raise ValueError("unexpected slot")
        gear[slot] = item

    def retained(slot):
        return 0 if slot in replacements else HOSTS[slot][1]

    effects = [
        0,
        retained("TRINKET_2"),
        retained("MAIN_HAND"),
        0,
        0,
        0,
        0,
        retained("TRINKET_1") if keeper else 0,
        7983 if "OFF_HAND" not in replacements else 0,
    ]
    return encode(gear).rstrip() + " " + " ".join(map(str, effects)) + "\n"
