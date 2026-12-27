"""Frozen EU/US markets for the archived Slayer, with separate physical and combat keys."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json

from .fury81_probe import command
from .fury_combinations import BUDGET
from .fury_slot_combat import HANDS, Item, OIL
from .fury90_import import SLOTS
from .fury90_market_join import METADATA

ELIGIBLE = "9bb92664c1b3f2dbd4b3b75b6921f5d5798be26edc878b59b949887789dd16c6"


# M84 uses raw-order Rust tables plus a native probe for effects and gaps.
# Its selector omits the historical M69 join, so the two diagnostic flags
# are false. Physical variants, price ladders and combat inputs are identical.
FAST_METADATA = "43954507740a7f20eef7ed1747564b6a114447bdde550c5598f667ebf9bcb831"
FAST_ELIGIBLE = "47160373f5d671f630ba07d1def9b30e85ffe17e1298336a0be012b4e7b37b4b"


def verified(path, *digests):
    data = path.read_bytes()
    if sha256(data).hexdigest() not in digests:
        raise ValueError(f"unverified {path.name}")
    return map(json.loads, data.splitlines())


def placements(candidate):
    for slot in candidate["slots"]:
        if slot not in SLOTS:
            raise ValueError("invalid gear slot")
        name = slot.lower().replace("finger_", "finger").replace("trinket_", "trinket")
        yield slot, command(candidate["change"], name)


def markets(root):
    return verified(root / "m82/market/eligible.jsonl", ELIGIBLE, FAST_ELIGIBLE)


def static(item, slot):
    """None means route the entire outfit to native combat."""
    if (
        item["gildra_no_item_effects"] is not True
        or item.get("gildra_item_handlers_v1")
        or item.get("gildra_item_spells_v1")
        or item["set_id"]
        or item["unknown_bonus_count"]
        or not item["redirected_stats_known"]
        or not item["content_tuning_known"]
    ):
        return None
    stats = item["gildra_applied_stats_v1"]
    # This pinned intake contains no dynamic gains from tertiary stats.
    if len(stats) != 46 or any(int(v) != v for v in stats) or any(stats[21:23]):
        return None
    ratings = list(map(int, stats[27:31]))
    weapon = ()
    if (slot in HANDS) != (item["item_class"] == 2):
        raise ValueError("unexpected weapon placement")
    if slot in HANDS:
        w = item.get("gildra_weapon")
        if not w or min(w["dps"], w["speedSeconds"], w["maxDamage"]) <= 0:
            return None
        weapon = (
            w["dps"],
            round(1000 * w["speedSeconds"]),
            (w["minDamage"] + w["maxDamage"]) / 2,
        )
        # The market probe disables both temporary enchants.
        ratings[0] += OIL
        ratings[1] += OIL
    return Item(item["id"], int(stats[0]), tuple(ratings), int(stats[36]), weapon)


@dataclass(frozen=True)
class Placement:
    slot: str
    key: str
    command: str
    level: int
    lots: tuple
    equip: dict
    item: Item | None


def quote(base, picks):
    """All archived equipment lots are indivisible single copies."""
    slots = {p.slot for p in picks}
    if len(slots) != len(picks):
        return None
    final = [v for v in base if v["slotType"] not in slots] + [p.equip for p in picks]
    ids = Counter(v["itemId"] for v in final)
    counts = Counter(v.get("limitCategoryId") for v in final)
    for v in final:
        category = v.get("limitCategoryId")
        if v["uniqueEquipped"] and ids[v["itemId"]] > 1:
            return None
        if category and counts[category] > v["limitQuantity"]:
            return None
    parts = []
    used = set()
    cost = 0
    for p in picks:
        for price, auction in p.lots:
            if auction not in used:
                used.add(auction)
                parts.append((p.slot, p.key, auction, price))
                cost += price
                break
        else:
            return None
    return (cost, tuple(parts)) if cost <= BUDGET else None


def inventory(root):
    meta = {
        json.dumps(r["change"], sort_keys=True): r["item"]
        for r in verified(root / "m82/market/metadata.jsonl", METADATA, FAST_METADATA)
    }
    for market in markets(root):
        offers = []
        seen = set()
        for row in market["candidates"]:
            item = meta[json.dumps(row["change"], sort_keys=True)]
            if item["id"] != row["equip"]["itemId"] or item["ilevel"] != row["level"]:
                raise ValueError("different item or level")
            lots = []
            for auction, price, qty in row["lots"]:
                if qty != 1 or auction in seen or not 0 < price <= BUDGET:
                    raise ValueError("unverified stock")
                seen.add(auction)
                lots.append((price, auction))
            for slot, cmd in placements(row):
                offers.append(
                    Placement(
                        slot,
                        row["key"],
                        cmd,
                        row["level"],
                        tuple(sorted(lots)),
                        row["equip"],
                        static(item, slot),
                    )
                )
        if (
            len(seen) != market["counts"]["eligible"]
            or {p.slot for p in offers} != SLOTS.keys()
        ):
            raise ValueError("incomplete coverage")
        yield (market["snapshot"], market["realm"]), market["base"], offers
