"""Optional M95 final-outfit adapter for the archived Slayer and M82 markets."""

from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json

from .fury90_combat import equipped
from .fury90_import import SLOTS, archive
from .fury90_inputs import (
    FAST_METADATA,
    METADATA,
    markets,
    placements,
    static,
    verified,
)

# First ItemSetSpell threshold in M63. No other incoming sets are covered.
THRESHOLDS = {
    321: 2,
    560: 2,
    563: 3,
    569: 3,
    667: 2,
    814: 4,
    816: 4,
    1118: 2,
    1121: 2,
    1458: 2,
}
# Exact (command, item, level) triples checked by fury90_passive_proof.
MATCHED = "4dd2019eea5e983045ecc18f8806d73ee74168ab1ade4caab623c9e5ba026c4d"


def inactive(item):
    if item.get("gildra_item_handlers_v1"):
        return None
    spell = item.get("gildra_item_spells_v1")
    group = item["set_id"]
    if group and group not in THRESHOLDS:
        return None
    if item["gildra_no_item_effects"] is True:
        return "set" if group and not spell else None
    if (
        item["gildra_no_item_effects"] is not False
        or item.get("gildra_item_handlers_v1") != []
    ):
        return None
    if spell == [226221, 5, 0, -1, -1] and group == 0:
        return "legacy"
    if spell == [336126, 0, 0, -1, -1] and group == 1458 and item["id"] == 245751:
        return "medallion"
    return None


def candidates(root):
    def key(row):
        return json.dumps(row["change"], sort_keys=True)

    records = {
        key(r): (r["item"], kind)
        for r in verified(root / "m82/market/metadata.jsonl", METADATA, FAST_METADATA)
        if (kind := inactive(r["item"]))
    }
    variants = {}
    links = set()
    for market in markets(root):
        for row in market["candidates"]:
            found = records.get(key(row))
            if not found:
                continue
            raw, kind = found
            group = raw["set_id"]
            if (raw["id"], raw["ilevel"], group) != (
                row["equip"]["itemId"],
                row["level"],
                row["equip"].get("setId", 0),
            ):
                raise ValueError("unmatched passive metadata")
            for slot, command in placements(row):
                if kind != "set":
                    links.add((command, raw["id"], raw["ilevel"]))
                item = static(
                    dict(
                        raw,
                        gildra_no_item_effects=True,
                        gildra_item_spells_v1=[],
                        set_id=0,
                    ),
                    slot,
                )
                if item is not None:
                    ident = (slot, command, row["key"], row["level"])
                    record = (item, group, kind)
                    if variants.setdefault(ident, record) != record:
                        raise ValueError("ambiguous passive item")
    if sha256(json.dumps(sorted(links)).encode()).hexdigest() != MATCHED:
        raise ValueError("unverified passive effect variants")
    return variants


class Passive:
    """Resolve after compatibility and budget checks, before scoring."""

    def __init__(self, root):
        _, items, _ = archive()
        self._owned = equipped(items)
        self._sets = {
            slot: items[name].get("set", {}).get("item_set", {}).get("id", 0)
            for slot, name in SLOTS.items()
        }
        self._variants = candidates(root)

    def _record(self, p):
        return self._variants.get((p.slot, p.command, p.key, p.level))

    def source(self, p):
        record = self._record(p)
        return record[2] if record else None

    def inspect(self, outfit, owned):
        if owned != self._owned:
            return None, ("different actor",)
        final = self._sets.copy()
        changed = set()
        picks = []
        groups = set()
        reasons = []
        for p in outfit.picks:
            if p.slot not in final or p.slot in changed:
                return None, ("invalid slot",)
            changed.add(p.slot)
            group = 0
            record = self._record(p)
            if record:
                item, group, _ = record
                if p.item is not None and p.item != item:
                    reasons.append(f"changed passive item {p.slot}")
                p = replace(p, item=item)
                if group:
                    groups.add(group)
            elif p.item is None:
                reasons.append(f"unsupported {p.slot}")
                continue
            if (p.item.ident, group) != (
                p.equip.get("itemId"),
                p.equip.get("setId", 0),
            ):
                reasons.append(f"unmatched metadata {p.slot}")
            final[p.slot] = group
            picks.append(p)
        if outfit.enhancements and any(
            v.slot in changed for v in outfit.enhancements.selected
        ):
            reasons.append("changed enhancement host")
        counts = Counter(final.values())
        for group in sorted(groups):
            if counts[group] >= THRESHOLDS[group]:
                reasons.append(f"set threshold {group}")
        if reasons:
            return None, tuple(reasons)
        return replace(outfit, picks=tuple(picks)), ()

    def resolve(self, outfit, owned):
        return self.inspect(outfit, owned)[0]

    def reasons(self, outfit, owned):
        return self.inspect(outfit, owned)[1]

    def inputs(self, outfit, owned):
        resolved = self.resolve(outfit, owned)
        return resolved.inputs(owned) if resolved is not None else None
