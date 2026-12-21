"""Second Wind on the unmodified raid target, without a shared trinket cooldown."""
from copy import copy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from native_regen import REVISIONS
from native_utility import ENCOUNTER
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


TABLE = Path(__file__).with_name("native-second-wind.json")
SHA256 = "e0c8bdfa87b261541261867826d4c9ab3e81640f4bfc05be0e416d9e68929241"


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("Changed Second Wind measurements")
    data = json.loads(raw)
    if any(data.get(k) != v for k, v in dict(**REVISIONS, patch=PATCH).items()):
        raise ValueError("Different Second Wind revisions")
    return {r["spec"]: r for r in data["rows"]}


def validate(bundle, primary, original, catalog):
    marker = bundle/"MANA-REVISION"
    if (not marker.is_file() or marker.read_text().strip() != PATCH
            or original["trinket2"] or primary["trinket2"]):
        raise ValueError("Second Wind requires an empty second slot and a measured engine")
    for ident in primary.values():
        if ident and any((effect.get("onUse") or {}).get("categoryId") == 2554
                         for effect in catalog.items[ident].get("itemEffects", [])):
            raise ValueError("Unverified shared mana cooldown")


def checked_row(catalog, spec, engine, gear, slot, trial, encounter):
    record = measurements().get(spec)
    if not record or digest(encounter) != ENCOUNTER or record["trial"] != digest(trial):
        raise ValueError("Unverified Second Wind encounter or trial")
    row = project(catalog, spec, engine, gear, slot)
    if digest(row) != record["row"]:
        raise ValueError("Changed Second Wind stats")
    return row, record["after"]
