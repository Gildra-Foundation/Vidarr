"""Reproduce the two trinket slots, including the empty second slot used by DEV."""
import argparse
import json
from pathlib import Path

from market_jobs import demos
from native_dispels import measurements, TRINKETS
from native_loot import compare
from player_gear import SLOTS
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require
from verify_ironweave_ranking import inputs

ZONE = {18370:"dire-maul",18371:"dire-maul",11832:"blackrock-depths"}


def replay(database,bundle,report):
    catalog = MarketCatalog.load(database)
    results = {}
    for spec,i,slot in measurements(True):
        index = 12 if slot=="trinket1" else 13
        for empty in ([False,True] if index==13 and spec in ("rogue-combat","warrior-fury") else [False]):
            profile = control(spec,index) if empty else demos()[spec]
            player,book = inputs(spec,catalog,lambda _:dict(profile=profile,locations=[ZONE[i]]))
            swap = [dict(slot=SLOTS[index],item={"id":i})]
            result = compare(bundle,spec,player,book,swap,empty=empty,verify=True)
            require(result["changes"]=={slot:i} and result["emptySlots"]==([slot] if empty else []),
                    "Unexpected starting gear")
            if i==18370:
                require(result["noIncomingMelee"],"Unverified dodge")
            else:
                require(result["unmodeledUtilitySpells"]==TRINKETS[i],"Unverified mana")
                if empty:
                    require(result["gain"]==result["standardError"]==0,"Unexpected mana gain")
            key = f"{spec}-{i}-{slot}"+("-empty" if empty else "")
            results[key] = result
            print(key,result["gain"],flush=True)
    require(len(results)==32,"Missing trinket control")
    report.write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    replay(**vars(parser.parse_args()))
