"""A drop is a repeatable acquisition route, never an auction lot."""
from collections import Counter, defaultdict
from functools import lru_cache
import json

from loot_catalog import VERIFIED
from suffix_drops import OUTPUT as SUFFIXES
from player_gear import SLOTS
from variants import CATALOG_SHA256, Variant


@lru_cache(maxsize=1)
def locations():
    data = json.loads(VERIFIED.read_bytes())
    if data["catalog"]!=CATALOG_SHA256 or data["edition"]!="forever":
        raise ValueError("Incompatible loot catalog")
    return data["sources"]


@lru_cache(maxsize=1)
def conditional_drops():
    data=json.loads(SUFFIXES.read_bytes())
    if data["catalog"]!=CATALOG_SHA256 or data["edition"]!="forever":
        raise ValueError("Incompatible random property catalog")
    return data["sources"]


def choices():
    return [dict(id=k,kind=v["kind"],name=v["name"],count=len(v["drops"]),randomCount=len(conditional_drops().get(k,[])))
            for k,v in locations().items()]


def selection(body):
    mode = body.get("source","market")
    ids = body.get("locations",[])
    if (mode not in ("market","loot","combined") or not isinstance(ids,list) or
            bool(ids)!=(mode!="market") or len(ids)>len(locations()) or
            any(not isinstance(i,str) or not locations().get(i,{}).get("drops") for i in ids) or
            len(set(ids))!=len(ids)):
        raise ValueError("Select verified Forever locations")
    return mode,sorted(ids)


def add_drops(book,ids,faction=None,*,random_properties=False):
    routes = defaultdict(list)
    for slug in ids:
        source = locations()[slug]
        for row in source["drops"]:
            if row.get("friendly"):
                side = {1:"alliance", 2:"horde"}.get(faction)
                if not side or side in row["friendly"]:
                    continue
            routes[Variant(row["id"])].append(dict(location=slug,kind=source["kind"],zone=source["name"],
                zoneId=source["zoneId"],boss=row["boss"],npcId=row["npcId"],evidence=row.get("evidence",source["source"]),
                **({"encounterId":row["encounterId"]} if "encounterId" in row else {})))
        if random_properties:
            for row in conditional_drops().get(slug,[]):
                for suffix in row["suffixes"]:
                    routes[Variant(row["id"],suffix)].append(dict(location=slug,kind=source["kind"],zone=source["name"],
                        zoneId=source["zoneId"],boss=row["boss"],npcId=row["npcId"],evidence=source["source"],
                        randomSuffix=suffix))
    book.drops = dict(routes)
    book.quote.cache_clear()
    book.counts["dropVariants"] = len(routes)


def changes_for(player,gear,book):
    # Reserve unchanged items first, then exact movable copies. A new enchant
    # can reuse a surplus base, just as in Improvements.payment.
    worn = Counter(x for x in gear if x.base)
    missing = worn-player.owned
    surplus = Counter()
    for w,n in (player.owned-worn).items():
        surplus[w.variant] += n
    result = []
    for i,w in enumerate(gear):
        old = player.original[i]
        if w==old:
            continue
        def name(x):
            return player.catalog.name(x.variant) if x.base else None
        row = dict(slot=SLOTS[i],item=w.proto(),name=name(w),oldItem=old.proto(),oldName=name(old),
                   acquisition="owned" if w.base else "remove")
        if missing[w]:
            missing[w] -= 1
            if w.enchant and surplus[w.variant]:
                surplus[w.variant] -= 1
            elif w.variant in book.drops:
                row.update(acquisition="loot",sources=book.drops[w.variant])
            else:
                row.update(acquisition="market")
        result.append(row)
    return result
