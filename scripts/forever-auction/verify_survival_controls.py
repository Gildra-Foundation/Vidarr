"""Reproduce the measured defensive swaps against occupied and empty slots."""
import argparse
import json
from pathlib import Path

from market_jobs import demos
from native_survival import measurements, EFFECTS, RING
from native_loot import compare
from player_gear import SLOTS
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require
from verify_ironweave_ranking import inputs


def replay(database,bundle,report):
    catalog = MarketCatalog.load(database)
    results = {}
    for spec,i,slot in measurements():
        index = {"finger1":10,"finger2":11,"trinket1":12,"trinket2":13}[slot]
        zone = "zul-farrak" if i==RING else "blackmaw-hold"
        for empty in ([False,True] if index in (11,13) and spec in ("rogue-combat","warrior-fury") else [False]):
            profile = control(spec,index) if empty else demos()[spec]
            player,book = inputs(spec,catalog,lambda _:dict(profile=profile,locations=[zone]))
            swap = [dict(slot=SLOTS[index],item={"id":i})]
            result = compare(bundle,spec,player,book,swap,empty=empty,verify=True)
            require(result["changes"]=={slot:i} and result["emptySlots"]==([slot] if empty else []),
                    "Unexpected starting gear")
            require(result["noIncomingMelee"] and result["unmodeledUtilitySpells"]==EFFECTS[i] and
                    result.get("unmodeledHealthPer5")== (12 if i==RING else None),"Missing limitations")
            key = f"{spec}-{i}-{slot}"+("-empty" if empty else "")
            results[key] = result
            print(key,result["gain"],flush=True)
    report.write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    replay(**vars(parser.parse_args()))
