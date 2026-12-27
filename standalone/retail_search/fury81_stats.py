"""Encode verified bare static equipment for the level 81 Thane."""

HANDS = ("main_hand", "off_hand")
PLATE = ("head", "shoulders", "chest", "waist", "legs", "feet", "wrists", "hands")
STATS = "strength armor displayed_ap white_ap main_ap off_ap crit_rating haste_rating mastery_rating versatility_rating crit haste mastery versatility reduction".split()
METADATA = "cf8737c929441ffd7e6072e1338283099f5aad09ae295494c4f7bdaee9ef2be0"


def encode(gear, mode):
    """Input is bare static equipment with no answers from the combat trace."""
    if len(gear) != 16:
        raise ValueError("incomplete equipment")
    values = [v["gildra_applied_stats_v1"] for v in gear.values()]
    if any(len(row) != 46 or any(not 0 <= x == int(x) for x in row) for row in values):
        raise ValueError("invalid stats")
    stats = list(map(sum, zip(*values, strict=True)))
    if any(x and i not in (0, 2, 27, 28, 29, 30, 36) for i, x in enumerate(stats)):
        raise ValueError("unexpected stat")
    plate = all(
        (gear[slot]["item_class"], gear[slot]["item_subclass"]) == (4, 4)
        for slot in PLATE
    )
    fields = [
        mode,
        int(stats[0]),
        int(stats[36]),
        str(plate).lower(),
        *map(int, stats[27:31]),
    ]
    for slot in HANDS:
        hand = gear[slot]["gildra_weapon"]
        speed = hand["speedSeconds"] * 1000
        if abs(speed - round(speed)) > 1e-6:
            raise ValueError("invalid speed")
        fields.extend([hand["minDamage"], hand["maxDamage"], hand["dps"], round(speed)])
    return " ".join(map(str, fields)) + "\n"
