"""Resolve auction payloads to the precise base item and random suffix equipped by WoWSims."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from auctions import positive_int


CATALOG_SHA256 = "1981c5fcee1e10265ba90436df9411c251892d39212f5aff98e3de3b44985234"


@dataclass(frozen=True, order=True)
class Variant:
    base: int
    suffix: int = 0

    def equipment(self):
        if self.suffix:
            return {"id": self.base, "randomSuffix": self.suffix}
        return {"id": self.base}


def raid_effects():
    raw = Path(__file__).with_name("raid-effects.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "7d8cbc32bb02d5e5f84281015db02d7c03501461cf84bc40e32fde6fffe528c5":
        raise ValueError("Unexpected Forever raid effects")
    return json.loads(raw)


def raid_base_items():
    raw = Path(__file__).with_name("raid-items.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "a7ed86a8b92bad969bbb030d6a7adc88140d63cd1791efd04dfe0f911604a5be":
        raise ValueError("Unexpected Forever raid supplement")
    return json.loads(raw)["items"]


def raid_items():
    return raid_base_items() + raid_effects()["items"]


class MarketCatalog:
    def __init__(self, items, suffixes, enchants=()):
        self.items = {r["id"]: r for r in items}
        self.suffixes = {r["id"]: r for r in suffixes}
        self.enchants = {}
        for record in enchants:
            self.enchants.setdefault(record["effectId"], []).append(record)

    @classmethod
    def load(cls, path):
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != CATALOG_SHA256:
            raise ValueError("Unexpected Forever market catalog")
        document = json.loads(data)
        extra = raid_items() + raid_effects()["owned"]
        if {i["id"] for i in document["items"]}.intersection(i["id"] for i in extra):
            raise ValueError("Raid supplement overlaps base database")
        document["items"].extend(extra)
        return cls(document["items"], document["randomSuffixes"], document["enchants"])

    def resolve(self, payload):
        item = self.items.get(payload["id"])
        if item is None:
            return None, "outsideCatalog"
        if set(item.get("scalingOptions", {})) != {"0"}:
            return None, "unresolvedScaling"
        if set(payload) - {"id", "bonus_lists"}:
            return None, "unresolvedPayload"
        bonuses = payload.get("bonus_lists", [])
        if bonuses == [] and not item.get("randomSuffixOptions"):
            return Variant(item["id"]), "baseBuyout"
        if (not isinstance(bonuses, list) or len(bonuses) != 1 or not positive_int(bonuses[0])
                or bonuses[0] not in self.suffixes or bonuses[0] not in item.get("randomSuffixOptions", [])):
            return None, "unresolvedSuffix"
        return Variant(item["id"], bonuses[0]), "suffixBuyout"

    def name(self, variant):
        name = self.items[variant.base]["name"]
        return name + " " + self.suffixes[variant.suffix]["name"] if variant.suffix else name

    def raw_stats(self, variant):
        """Permanent raw stats for ordering. Fight requests retain the actual suffix and its effects."""
        base = self.items[variant.base]["scalingOptions"]["0"]
        stats = {int(k): value for k, value in base.get("stats", {}).items()}
        if variant.suffix:
            points = base["randPropPoints"]
            for index, allocation in enumerate(self.suffixes[variant.suffix].get("stats", [])):
                if allocation:
                    numerator = allocation * points
                    rounded = (abs(numerator) + 5000) // 10000
                    stats[index] = stats.get(index, 0) + (rounded if numerator >= 0 else -rounded)
        return stats
