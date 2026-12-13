"""Reproduce the measured caster and stationary rotations through the actual loot comparison path."""
import argparse
import json
from pathlib import Path

from auctions import Buyouts
from loot_sources import add_drops,locations
from native_loot import compare
from native_cast_items import RECORDS,MARKERS
from player_gear import SLOTS,PlayerGear
from verify_armor_swaps import control
from variants import MarketCatalog,Variant
from verify_dev_gear import require
from verify_native_drops import controls


def verify(database,bundle,folder,only=None):
    catalog=MarketCatalog.load(database)
    profiles=dict(controls(bundle,catalog))
    folder.mkdir(exist_ok=True,parents=True)
    errors=[]
    for i,r in RECORDS.items():
        if only and i not in only:
            continue
        spec,slot=r["spec"],r["slot"]
        player=profiles[spec][3]
        zones=[k for k,z in locations().items() if any(d["id"]==i for d in z["drops"])]
        book=Buyouts([])
        add_drops(book,zones,player.faction)
        index=next(j for j in player.eligible_slots(catalog.items[i]) if j=={"main_hand":14,"off_hand":15,"trinket2":13,"hands":6,"head":0,"waist":7,"ranged":16}[slot])
        path=folder/f"{i}.json"
        empty = slot in ("hands","trinket2","head","waist") or i == 13353
        if empty:
            if i==274159:
                try:
                    compare(bundle,spec,player,book,[dict(slot=SLOTS[index],item={"id":i})],verify=True)
                except ValueError as exc:
                    require("Set bonus" in str(exc) or "Unverified caster baseline" in str(exc),"Wrong exclusion")
                else:
                    raise ValueError("Unverified set loss")
            player=PlayerGear(control(spec,index),catalog)
        try:
            require(Variant(i) in book.drops,"Missing source")
            result=compare(bundle,spec,player,book,[dict(slot=SLOTS[index],item={"id":i})],verify=True,empty=empty)
            require(result["changes"]=={slot:i} and result["iterations"]==750
                    and result.get("unmodeledUtilitySpells")==
                    (None if i in MARKERS else [e["buffId"] for e in catalog.items[i]["itemEffects"]]),
                    "Different comparison")
            if i in (3456,9492,11808,13353,13382):
                require(result.get("onUseExcluded") is True,"Missing activation limitation")
            if i in (9419,10844,18082,18396,273003):
                require(result.get("noHarmfulSpellCasts") is True,"Missing rotation limitation")
            if i == 18354:
                require(result.get("petFamily") == "Succubus","Missing pet restriction")
            if i == 5198:
                require(result.get("noRangedAttacks") is True,"Missing wand restriction")
            if i == 276743:
                require(result.get("noIncomingBleed") is True,"Missing bleed restriction")
            if i in (273041,276743):
                require(result.get("noIncomingMelee") is True,"Missing incoming limitation")
            path.write_text(json.dumps(result,indent=2)+"\n")
            print("PASS",spec,i,result["gain"],flush=True)
        except (ValueError,RuntimeError,AssertionError) as exc:
            errors.append(i)
            print("ERROR",spec,i,str(exc)[:155],flush=True)
    require(not errors,f"Failed comparisons: {errors}")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","folder"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--only",type=int,nargs="+",choices=tuple(RECORDS))
    verify(**vars(parser.parse_args()))
