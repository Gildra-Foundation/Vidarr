"""Reproduce the exact preset replacements through the public comparison code."""
import argparse
import json
from pathlib import Path

from loot_sources import locations
from market_jobs import demos
from native_axes import measurements
from native_loot import compare
from variants import MarketCatalog
from verify_dev_gear import require
from verify_ironweave_ranking import inputs


def replay(database,bundle,report):
    catalog = MarketCatalog.load(database)
    results = {}
    for spec,i,slot in measurements():
        zone, = [k for k,z in locations().items() if any(d["id"]==i for d in z["drops"])]
        player,book = inputs(spec,catalog,lambda s:dict(profile=demos()[s],locations=[zone]))
        wire = {"main_hand":"MainHand","off_hand":"OffHand"}[slot]
        result = compare(bundle,spec,player,book,[dict(slot=wire,item={"id":i})],verify=True)
        require(result["changes"]=={slot:i} and result["emptySlots"]==[],"Wrong occupied slot")
        key = f"{spec}-{i}-{slot}"
        results[key] = result
        print(key,result["gain"],flush=True)
    require(len(results)==18,"Missing comparison")
    report.write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    replay(**vars(parser.parse_args()))
