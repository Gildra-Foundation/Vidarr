"""Verify the archived Slayer profile against a native item import."""

from .fury90_import import options

RATINGS = ("crit_rating", "haste_rating", "mastery_rating", "versatility_rating")


def compare(slot, item, actual):
    ids = [s["spell"]["id"] for s in item.get("spells", [])]
    if (
        actual["id"] != item["item"]["id"]
        or actual["ilevel"] != item["level"]["value"]
        or actual["set_id"] != item.get("set", {}).get("item_set", {}).get("id", 0)
        or actual["encoded_item"] != actual["name"] + options(slot, item)
        or actual["socket_colors"].count(7) != len(item.get("sockets", []))
        or actual.get("gildra_item_spells_v1", [])[::5] != ids
        or actual.get("gildra_item_handlers_v1", [])[::4]
        != (ids + ([1241723] if slot == "off_hand" else []))
        or actual["unknown_bonus_count"]
        or not 0 <= actual["required_level"] <= 90
        or actual["required_profession_id"]
        or not actual["content_tuning_known"]
        or not actual["redirected_stats_known"]
    ):
        raise ValueError(f"unverified {slot}")
    if "weapon" in item:
        weapon, roll = item["weapon"], actual["gildra_weapon"]
        if (roll["minDamage"], roll["maxDamage"], roll["speedSeconds"] * 1000) != (
            weapon["damage"]["min_value"],
            weapon["damage"]["max_value"],
            weapon["attack_speed"]["value"],
        ):
            raise ValueError("unmatched weapon")
    stats = {
        v["type"]["type"].lower(): v["value"]
        for v in item["stats"]
        if not v.get("is_negated")
    }
    strength = sum(
        actual.get(k, 0) for k in ("strength", "stragi", "strint", "stragiint")
    )
    if (strength, actual.get("stamina", 0)) != (
        stats.get("strength", 0),
        stats.get("stamina", 0),
    ):
        raise ValueError("unmatched strength or stamina")
    # Compare pre-oil ratings. The M70 applied-stats vector already includes oils.
    armory = [stats.get(k, 0) for k in (*RATINGS[:3], "versatility")]
    native = [actual.get(k, 0) for k in RATINGS]
    if native != armory:
        return dict(armory=armory, simc=native)
