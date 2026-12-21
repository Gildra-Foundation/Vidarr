"""Reproduce the additional examples used for vacant second slots on DEV."""
import argparse
import json
from pathlib import Path

from native_loot import compare
from native_survival import CONTROL, NIGHTSKULKER
from player_gear import SLOTS
from variants import MarketCatalog
from verify_control_search import body, CASES
from verify_dev_gear import require
from verify_ironweave_ranking import inputs


def replay(database,bundle,report):
    catalog = MarketCatalog.load(database)
    results = {}
    for key,(spec,i,index) in CASES.items():
        slot = "finger2" if i==NIGHTSKULKER else "trinket2"
        player,book = inputs(key,catalog,body)
        swap = [dict(slot=SLOTS[index],item={"id":i})]
        result = compare(bundle,spec,player,book,swap,empty=True,verify=True)
        require(result["changes"]=={slot:i} and result["emptySlots"]==[slot]
                and result["unmodeledUtilitySpells"]==CONTROL[i] and result["noIncomingMelee"],
                "Unexpected control swap")
        if i==NIGHTSKULKER:
            require(result["gain"]==result["standardError"]==0,"Unexpected movement gain")
        results[key] = result
        print(key,result["gain"],flush=True)
    report.write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    replay(**vars(parser.parse_args()))
