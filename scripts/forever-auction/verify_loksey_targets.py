"""Replay the comparison path for all targets, including non-winning Loksey alternatives."""
import argparse
import json
from pathlib import Path

from native_loot import compare
from native_mobs import TYPES
from verify_dev_gear import require
from verify_loksey_reference import inputs
from variants import MarketCatalog


def replay(database,bundle,report):
    catalog = MarketCatalog.load(database)
    results = {}
    for spec in ("rogue-combat","warrior-fury"):
        for target in TYPES:
            player,book = inputs(spec,target,catalog)
            swap = {"slot":"Ranged","item":{"id":274292}}
            result = compare(bundle,spec,player,book,[swap],slots=[16])
            require(result["targetType"]==target and result["bonusActive"]==(target==1)
                    and result["emptySlots"]==["ranged"] and result["gain"]>0,
                    "Unexpected target treatment")
            results[f"{spec}-{target}"] = result
            print(spec,target,result["gain"],flush=True)
    report.write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    replay(**vars(parser.parse_args()))
