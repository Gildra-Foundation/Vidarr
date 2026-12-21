"""Restrict a new Hand of Justice to separately measured trinket comparisons."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from auctions import with_gear
from calibrate import digest
from native_justice import ITEM, ITEM_HASH, PATCH, REVISIONS
from native_utility import ENCOUNTER

TABLE = Path(__file__).with_name("native-justice-swaps.json")
SHA256 = "ac88119f657b6a77116e2f5313676ee835a59611ae809fe4dc18253db9c71e14"


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("Unexpected trinket measurements")
    data = json.loads(raw)
    if data["revisions"] != REVISIONS | dict(patch=PATCH, item=ITEM_HASH, encounter=ENCOUNTER):
        raise ValueError("Unexpected trinket revisions")
    return {(spec, slot, old): record for spec, slot, old, *record in data["rows"]}


def starting_gear(spec, original, slot, swap, player):
    # Preserve the second native trinket. Mirror the pair for a search in slot 2.
    old = swap["oldItem"].get("id", 0)
    if (original["trinket1"] != ITEM or original["trinket2"] != 13965
            or digest(player.request["encounter"]) != ENCOUNTER
            or type(old) is not int or swap["oldItem"] != ({"id": old} if old else {})
            or (spec, slot, old) not in measurements()):
        raise ValueError("Unverified starting trinket")
    other = "trinket2" if slot == "trinket1" else "trinket1"
    return original | {slot: old, other: 13965}


def prepare(bundle, spec, engine, profile, original, slot, catalog):
    from native_loot import catalog_data, passive_row
    old = original[slot]
    item_hash, before, after, *expected = measurements()[spec, slot, old]
    rows = []
    if old:
        if digest(catalog.items[old]) != item_hash:
            raise ValueError("Different starting trinket")
        rows.append(passive_row(catalog, old, engine, original.values(), spec=spec, slot=slot))
    control = with_gear(engine, profile, original | {slot: rows[0]["id"] if old else 0})
    # Both binary paths use the corrected built-in ID, including the paladin.
    trial = with_gear(engine, profile, original | {slot: ITEM})
    if digest(control) != before or digest(trial) != after:
        raise ValueError("Different trinket profile")
    return catalog_data(bundle, engine, {old} if old else set(), rows), control, trial, expected
