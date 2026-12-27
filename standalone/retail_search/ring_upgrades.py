"""Trusted profile IDs and slot checks for ring upgrades."""

from .ring_replay import encode

PROFILES = {
    72: (
        "MID2_Warrior_Fury.simc",
        "e872cca507063e3d63b84e522688b4ad44b2f7f7664e50e3f5553cf3f858088c",
    ),
    251: (
        "MID2_Death_Knight_Frost.simc",
        "e4b1548df5fe2a13aaa6be8bcfa12694870f360e612655db373e8f047e566e1a",
    ),
}


def group_requests(cases, variants, keys):
    """Reuse only identical native arguments within one profile, seed and stage."""
    groups = {}
    for k in keys:
        overrides = {}
        hosts = cases[k]
        for i, h in enumerate(hosts, 1):
            item = "empty"
            if h:
                item = encode(variants[h["variant"]]["change"])
                if h["gem"]:
                    item += f",gem_id={h['gem']}"
                if h["enchant"]:
                    item += f",enchant_id={h['enchant']}"
            overrides[f"finger{i}"] = item
        groups.setdefault(tuple(overrides.items()), []).append(k)
    return groups


def check_gear(gear, hosts, variants, k):
    for i, h in enumerate(hosts, 1):
        actual = gear.get(f"finger{i}")
        if not h:
            if actual is not None:
                raise ValueError("slot was not cleared")
            continue
        v = variants[h["variant"]]
        attrs = dict(a.split("=", 1) for a in actual["encoded_item"].split(",")[1:])
        if (
            actual["id"] != v["change"]["itemId"]
            or actual["ilevel"] != v["level"]
            or actual["inventory_type"] != 11
            or not actual["gildra_no_item_effects"]
            or int(attrs.get("gem_id", 0)) != h["gem"]
            or int(attrs.get("enchant_id", 0)) != h["enchant"]
            or sorted(int(x) for x in attrs.get("bonus_id", "").split("/") if x)
            != sorted(v["change"].get("bonusIds", []))
        ):
            raise ValueError((k, actual["encoded_item"]))
