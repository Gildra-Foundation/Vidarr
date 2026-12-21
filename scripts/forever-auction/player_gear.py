"""Own and equip exact instances in a level-60 WoWSims Forever player profile."""
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path

from variants import Variant

RULES = json.loads(Path(__file__).with_name("equipment-rules.json").read_bytes())
SLOTS = [name.removeprefix("ItemSlot") for name, _ in sorted(RULES["slots"].items(),key=lambda x:x[1])]


def enum_name(raw, names):
    if isinstance(raw,str) and raw in names:
        return raw
    if type(raw) is int:
        for name,idx in names.items():
            if raw == idx:
                return name
    raise ValueError(f"Unknown profile enum {raw!r}")


@dataclass(frozen=True, order=True)
class Worn:
    base: int = 0
    suffix: int = 0
    enchant: int = 0

    @classmethod
    def from_item(cls, item):
        if not isinstance(item,dict) or set(item) - {"id","randomSuffix","enchant"}:
            raise ValueError("Unsupported equipped item fields")
        values = [item.get(field,0) for field in ("id","randomSuffix","enchant")]
        if any(type(n) is not int or n<0 for n in values) or (not values[0] and any(values)):
            raise ValueError("Invalid equipped item")
        return cls(*values)

    @property
    def variant(self):
        return Variant(self.base,self.suffix)

    def proto(self):
        if not self.base:
            return {}
        p = self.variant.equipment()
        if self.enchant:
            p["enchant"] = self.enchant
        return p


EMPTY = Worn()


class PlayerGear:
    def __init__(self, request, catalog):
        self.catalog = catalog
        self.request = deepcopy(request)
        parties = self.request["raid"]["parties"]
        players = [player for party in parties for player in party.get("players",[])]
        if len(players)!=1 or not parties[0].get("players") or self.request["raid"].get("targetDummies",0):
            raise ValueError("A single-player DPS profile is required")
        p = players[0]
        self.player = p
        specs = set(p) & RULES["specs"].keys()
        if len(specs)!=1:
            raise ValueError("Expected one player specialization")
        self.spec = specs.pop()
        spec_rules = RULES["specs"][self.spec]
        self.class_name = enum_name(p["class"],{k:v["id"] for k,v in RULES["classes"].items()})
        self.rules = RULES["classes"][self.class_name]
        self.dual_wield = spec_rules["dualWield"]
        race = enum_name(p["race"],RULES["races"])
        if self.class_name != spec_rules["className"] or race not in self.rules["races"]:
            raise ValueError("Class, race and specialization do not match")
        self.faction = RULES["factions"][race]
        self.professions = {RULES["professions"][enum_name(p.get(k,0),RULES["professions"])]
                            for k in ("profession1","profession2")}
        items = p["equipment"]["items"]
        if not 0 < len(items) <= len(SLOTS):
            raise ValueError("Expected equipment in WoWSims slot order")
        if p.get("enableItemSwap"):
            raise ValueError("Export a profile with one equipped set; alternate equipment is not priced yet")
        items.extend({} for _ in range(len(SLOTS)-len(items)))
        self.original = tuple(Worn.from_item(x) for x in items)
        self.owned = Counter(x for x in self.original if x.base)
        import gear_core
        if gear_core.library():
            rows = [(w.base,[w.suffix] if w.suffix else [],w.enchant,s) for s,w in enumerate(self.original)]
            gear_core.admit(self,rows,equipped=True)
            return
        for slot,x in enumerate(self.original):
            if not x.base:
                continue
            item = catalog.items.get(x.base)
            if (not item or (x.suffix and (x.suffix not in item.get("randomSuffixOptions",[])
                                           or x.suffix not in catalog.suffixes))
                    or slot not in self.eligible_slots(item)):
                raise ValueError(f"Invalid equipped item {x.base} in {SLOTS[slot]}")
            if x.enchant and not any(self.enchant_fits(effect,item) for effect in catalog.enchants.get(x.enchant,())):
                raise ValueError(f"Invalid enchant {x.enchant} on {item['name']} in {SLOTS[slot]}")
        if not self.valid(self.original):
            raise ValueError("Baseline violates weapon or unique-equipped restrictions")

    def enchant_fits(self,effect,item):
        if (item.get("type") not in (effect["type"],*effect.get("extraTypes",()))
                or effect.get("classAllowlist") and self.rules["id"] not in effect["classAllowlist"]
                or effect.get("requiredProfession")==RULES["professions"]["Enchanting"]
                    and effect["requiredProfession"] not in self.professions):
            return False
        kind,weapon = effect.get("enchantType",0),item.get("weaponType",0)
        if ((kind==1 and item.get("handType")!=4) or (kind==4 and weapon!=8)
                or ((kind==5)!=(weapon==5)) or ((kind==2)!=(weapon==7))):
            return False
        if effect["type"]==14 and item.get("rangedWeaponType") not in (1,2,3):
            return False
        return True

    def enchant_effect(self, worn):
        return next(e for e in self.catalog.enchants[worn.enchant]
                    if self.enchant_fits(e,self.catalog.items[worn.base]))

    def ranking_stats(self, worn):
        """Permanent stats of the equipped instance, irrespective of how it was acquired."""
        if not worn.base:
            return {}
        stats = self.catalog.raw_stats(worn.variant)
        if worn.enchant:
            for i,value in enumerate(self.enchant_effect(worn).get("stats",())):
                if value:
                    stats[i] = stats.get(i,0)+value
        return stats

    def eligible_slots(self, item):
        cls = self.rules
        if ((item.get("classAllowlist") and cls["id"] not in item["classAllowlist"])
                or item.get("reqLvl",0)>60 or item.get("factionRestriction",0) not in (0,self.faction)
                or (item.get("requiredProfession") and item["requiredProfession"] not in self.professions)):
            return ()
        kind = item.get("type",0)
        if kind == 13:
            weapon, hand = item.get("weaponType",0),item.get("handType",0)
            two_handed = cls["weapons"].get(str(weapon))
            if two_handed is None or (hand==4 and not two_handed):
                return ()
            if hand in (1,4):
                return (14,)
            off = self.dual_wield or weapon in (5,7)
            if hand==3:
                return (15,) if off else ()
            if hand==2:
                return (14,15) if off else (14,)
            return ()
        if kind==14:
            return (16,) if item.get("rangedWeaponType") in cls["ranged"] else ()
        if item.get("armorType") and item["armorType"] not in cls["armor"]:
            return ()
        if kind==11:
            return (10,11)
        if kind==12:
            return (12,13)
        return (kind-1,) if 1<=kind<=10 else ()

    def valid(self, gear):
        records = self.catalog.items
        if gear[15].base and records.get(gear[14].base,{}).get("handType")==4:
            return False
        unique,groups = set(),set()
        for x in gear:
            if x.base:
                item = records[x.base]
                if item.get("unique"):
                    if x.base in unique:
                        return False
                    unique.add(x.base)
                group = item.get("limitCategory")
                if group:
                    if group in groups:
                        return False
                    groups.add(group)
        return True

    def receipt(self, gear, market, budget):
        if hasattr(market,"improvements"):
            return market.improvements.payment(self,gear,market,budget)
        missing = Counter(x for x in gear if x.base) - self.owned
        total,ids = 0,[]
        for x,n in missing.items():
            if x.enchant:
                return None
            quote = market.quote(x.variant,n)
            if not quote:
                return None
            total += quote[0]
            if total>budget:
                return None
            ids.extend(quote[1])
        return total,tuple(sorted(ids))

    def fight(self, scorer, gear):
        self.player["equipment"]["items"] = [x.proto() for x in gear]
        return scorer.score(self.request)
