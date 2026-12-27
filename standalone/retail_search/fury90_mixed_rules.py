"""Re-derive jewelry target applicability from the pinned native M70 tables."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json

from .fury90_inputs import FAST_METADATA, METADATA, markets, verified

DIGEST = {
    "spell_item_enchantment": "0be38e08232daa7d39cecdfef7c6df52ccf4622ae1d54f88fe9ecfaa4187802c",
    "gem_data": "55738c79cd1363e066f474783b030e91560b76bf5835d002650dfab3a74f3883",
    "permanent_enchant": "c16a68f4f6fbd936601055bc2bc1a088a1ff0eee438ff1aa7c4a6a5e590b73ec",
}


def rows(root, table, count):
    data = (root / "m70/simc/engine/dbc/generated" / (table + ".inc")).read_bytes()
    if sha256(data).hexdigest() != DIGEST[table]:
        raise ValueError(f"unverified {table}")
    for line in data.decode().splitlines():
        if line.startswith("  {"):
            yield tuple(int(s.strip(), 0) for s in line[3:].split(",")[:count])


@dataclass(frozen=True)
class Rule:
    kind: str
    minimum: int
    maximum: int
    masks: tuple

    def applies(self, p):
        if p["ilevel"] < self.minimum or (self.maximum and p["ilevel"] > self.maximum):
            return False
        if self.kind == "gem":
            return p["socket_colors"] == [7, 0, 0]
        return any(
            cls == p["item_class"]
            and (not inventory or inventory & (1 << p["inventory_type"]))
            and (not subclass or subclass & (1 << p["item_subclass"]))
            for cls, inventory, subclass in self.masks
        )


def rules(root, enabled):
    masks = defaultdict(list)
    for ident, _, cls, inventory, subclass in rows(root, "permanent_enchant", 5):
        masks[ident].append((cls, inventory, subclass))
    prismatic = {
        enchant for _, enchant, color in rows(root, "gem_data", 3) if color == 14
    }
    result = {}
    for ident, gem, _, _, _, lo, hi, skill, rank in rows(
        root, "spell_item_enchantment", 9
    ):
        key = ("gem", gem) if gem else ("enchant", ident)
        if key not in enabled:
            continue
        if (
            skill
            or rank
            or (gem and ident not in prismatic)
            or (not gem and not masks[ident])
        ):
            raise ValueError(f"unverified native requirement {key}")
        if key in result:
            raise ValueError(f"ambiguous native enhancement {key}")
        result[key] = Rule(key[0], lo, hi, tuple(masks[ident]))
    if set(result) != enabled:
        raise ValueError(f"missing native enhancements {enabled-set(result)}")
    return result


def compare(hosts, items, native):
    # The observable subset differs per snapshot due to stock and prices.
    # Check every positive and negative host assignment within that subset.
    regional = defaultdict(set)
    for (snapshot, _, _, _), h in hosts.items():
        regional[snapshot].update((v.kind, v.id) for v in h.choices)
    for key, h in hosts.items():
        snapshot, realm, slot, variant = key
        p = items[key]
        if (
            (p["id"], p["ilevel"]) != (h.item, h.level)
            or p["socket_bonus_id"]
            or not p["gildra_no_item_effects"]
        ):
            raise ValueError("unverified jewelry metadata")
        expected = {k for k in regional[snapshot] if native[k].applies(p)}
        given = {(v.kind, v.id) for v in h.choices}
        if len(given) != len(h.choices):
            raise ValueError("ambiguous permission")
        yield dict(
            snapshot=snapshot,
            realm=realm,
            slot=slot,
            variant=variant,
            item=h.item,
            level=h.level,
            tested=len(regional[snapshot]),
            given=len(given),
            native=len(expected),
            invalid="/".join(
                f"{kind}-{ident}" for kind, ident in sorted(given - expected)
            ),
            omitted="/".join(
                f"{kind}-{ident}" for kind, ident in sorted(expected - given)
            ),
        )


def permissions(root, run, hosts):
    data = verified(run / "m82/market/metadata.jsonl", METADATA, FAST_METADATA)
    raw = {
        json.dumps(r["change"], sort_keys=True): r["item"]
        for r in data
        if r["change"]["slot"] in ("neck", "finger1", "finger2")
    }
    items = {}
    for market in markets(run):
        for c in market["candidates"]:
            for slot in c["slots"]:
                key = market["snapshot"], market["realm"], slot, c["key"]
                if key in hosts:
                    items[key] = raw[json.dumps(c["change"], sort_keys=True)]
    enabled = {(v.kind, v.id) for h in hosts.values() for v in h.choices}
    return compare(hosts, items, rules(root, enabled))
