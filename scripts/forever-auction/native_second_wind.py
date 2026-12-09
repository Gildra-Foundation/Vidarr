"""Second Wind on the unmodified raid target, without a shared trinket cooldown."""
from copy import copy
from calibrate import digest

ITEM = 11819
HASH = "12da6482be209a27bdb6aff0c3fc1554bdd6ece593bb604a92db51fce286421b"
PATCH = "91636a6fc2923b9b75dff8c39ba0a1ba255252e1dc06992dc6cf7cfb143cbb05"
SPECS = ("druid-balance", "mage-fire", "priest-shadow", "shaman-elemental", "warlock-destruction")


def project(catalog, spec, engine, gear, slot):
    from native_loot import passive_row
    if (spec not in SPECS or engine != "spec" or slot != "trinket2"
            or gear.get(slot) != ITEM or gear.get("trinket1") != 272438
            or digest(catalog.items[ITEM]) != HASH):
        raise ValueError("Unverified Second Wind placement")
    # The mountainous bonus affects ticks only. The caller pins a neutral encounter.
    item = dict(catalog.items[ITEM])
    del item["itemEffects"], item["areaTypes"]
    plain = copy(catalog)
    plain.items = catalog.items | {ITEM: item}
    row = passive_row(plain, ITEM, engine, gear.values(), spec=spec, slot=slot)
    row["effects"] = ["Forever: Second Wind (15604)"]
    return row
