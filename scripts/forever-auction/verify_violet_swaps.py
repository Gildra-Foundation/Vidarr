"""Reproduce the four winning empty-slot swaps and reject a second set piece."""
import argparse
import json
from pathlib import Path

from native_loot import compare
from native_sets import isolated
from native_violet import HELM, ROBE, SPELLS
from player_gear import SLOTS
from variants import MarketCatalog
from verify_dev_gear import require
from verify_ironweave_ranking import inputs
from verify_violet_search import body, CASES


def replay(database,bundle,report):
    catalog = MarketCatalog.load(database)
    results = {}
    for key,(spec,i,index) in CASES.items():
        slot = "head" if i==HELM else "chest"
        player,book = inputs(key,catalog,body)
        swap = [dict(slot=SLOTS[index],item={"id":i})]
        result = compare(bundle,spec,player,book,swap,empty=True,verify=True)
        require(result["changes"]=={slot:i} and result["emptySlots"]==[slot]
                and result["unmodeledUtilitySpells"]==SPELLS[i],"Different Violet swap")
        results[key] = result
        print(key,result["gain"],flush=True)
    try:
        isolated(catalog,ROBE,[ROBE,273051])
    except ValueError as exc:
        require(str(exc)=="Set bonus cannot be excluded","Unexpected exclusion")
    else:
        raise ValueError("Second set piece accepted")
    report.write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    replay(**vars(parser.parse_args()))
