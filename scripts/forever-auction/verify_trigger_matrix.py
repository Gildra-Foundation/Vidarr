"""Run every allowed placement through the actual secondary comparison path."""
import argparse
import json
from pathlib import Path

from auctions import Buyouts
from loot_sources import add_drops, locations
from native_conditional_events import measurements
from native_loot import compare
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls


def verify(database,bundle,folder,additional=False):
    catalog = MarketCatalog.load(database)
    examples = dict(controls(bundle,catalog))
    results = []
    for spec,i in measurements(additional):
        _,preset,_,player = examples[spec]
        book = Buyouts([])
        zones = [k for k,z in locations().items() if any(d["id"]==i for d in z["drops"])]
        add_drops(book,zones,player.faction)
        swap = dict(slot="MainHand",item={"id":i})
        actual = compare(bundle,spec,player,book,[swap])
        require(actual["noMeleeAttacks"] and not actual["emptySlots"] and actual["changes"]=={"main_hand":i}
                and actual["iterations"]==750 and "bonusActive" not in actual,"Unexpected comparison")
        results.append(dict(spec=spec,id=i,race=preset["race"],result=actual))
        print(spec,i,actual["gain"],flush=True)
    (folder/"matrix.json").write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--additional",action="store_true")
    verify(**vars(parser.parse_args()))
