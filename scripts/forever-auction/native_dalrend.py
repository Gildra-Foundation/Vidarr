"""Translate only measured Dal'Rend preset transitions, including a retained set piece."""
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from auctions import EquipLimits
from calibrate import digest
from native_armor import BONUS, ARMOR
from native_hands import translate
from native_regen import REVISIONS
from native_sets import isolated
from variants import MarketCatalog

PARTS = {"main_hand": 12940, "off_hand": 12939}
TABLE = Path(__file__).with_name("native-dalrend.json")
SHA256 = "b604a0c569c6cd11dc7ceefece2b67f9ad47e877d7fe9da99a45813a7c353aac"


@lru_cache(maxsize=1)
def measurements():
    raw = TABLE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("Unexpected Dal'Rend evidence")
    data = json.loads(raw)
    if data["revisions"] != REVISIONS:
        raise ValueError("Different Dal'Rend engines")
    return data


def transition(catalog, spec, primary, original, changed):
    if not changed or any(PARTS.get(k) != i for k, i in changed.items()):
        raise ValueError("Unexpected set swap")
    held = {}
    for slot, ident in primary.items():
        if not ident:
            continue
        if slot in changed:
            isolated(catalog, ident, primary.values())
            if original.get(slot):
                isolated(catalog, original[slot], original.values())
        elif ident in PARTS.values():
            if PARTS.get(slot) != ident:
                raise ValueError("Unexpected set slot")
            held[slot] = ident
    # Match the companion in the independent control on BOTH sides. The
    # before/after profile and combat digests also bind every unchanged slot.
    before = original | held
    updated = before | changed
    if not all(EquipLimits(catalog.items).valid(g) for g in (before, updated)):
        raise ValueError("Incompatible set placement")
    data = measurements()
    for i in (*held.values(), *changed.values()):
        if digest(catalog.items[i]) != data["items"][str(i)]:
            raise ValueError("Unexpected set member")
    key = [i for slot, i in PARTS.items() if slot in changed]
    matches = [r for r in data["rows"] if r["spec"] == spec and r["held"] == list(held.values())
               and r["changed"] == key]
    if len(matches) != 1:
        raise ValueError("Unverified set transition")
    return before, matches[0]


def prepare(bundle, catalog, engine, control, trial, evidence):
    from native_loot import catalog_data, engine_id
    if [digest(control), digest(trial)] != [evidence["control"], evidence["trial"]]:
        raise ValueError("Unexpected set profile")
    ids = set(evidence["held"] + evidence["changed"])
    records = {}
    for i in sorted(ids):
        item = deepcopy(catalog.items[i])
        if item.pop("setId") != 41 or item.pop("setName") != "Dal'Rend's Arms":
            raise ValueError("Different set")
        if i == 12939:
            stats = item["scalingOptions"]["0"]["stats"]
            stats[str(ARMOR)] = stats.pop(str(BONUS))
        records[i] = translate(MarketCatalog([item], []), i, engine, engine_id(engine, i))
    if len(ids) == 2:
        # Attach the aura to an incoming item so the initial state never
        # receives it. ForeverSims adds this field to melee and ranged power.
        records[evidence["changed"][-1]]["stats"]["attackPower"] = 50
    if digest(records) != evidence["records"]:
        raise ValueError("Unexpected set conversion")
    return catalog_data(bundle, engine, ids, list(records.values()))
