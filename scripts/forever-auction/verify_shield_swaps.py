"""Reproduce the two defensive items with an empty slot and reject active targets."""
import argparse
import json
from pathlib import Path

from native_loot import compare
from player_gear import SLOTS
from variants import MarketCatalog
from verify_shield_search import body, CASES
from verify_dev_gear import require
from verify_ironweave_ranking import inputs


def replay(database,bundle,report):
    catalog = MarketCatalog.load(database)
    results = {}
    for key,(spec,i,index) in CASES.items():
        slot = "off_hand"
        player,book = inputs(key,catalog,body)
        swap = [dict(slot=SLOTS[index],item={"id":i})]
        result = compare(bundle,spec,player,book,swap,empty=True,verify=True)
        require(result["changes"]=={slot:i} and result["emptySlots"]==[slot] and result["noIncomingMelee"]
                and result["preset"]==("warrior-fury-orc-control" if i==9404 else spec)
                and result["unmodeledUtilitySpells"]==[12438 if i==9404 else 1291908],
                "Unexpected defensive swap")
        player.request["raid"]["tanks"] = [dict(type="Player",index=0)]
        try:
            compare(bundle,spec,player,book,swap,empty=True,verify=True)
        except ValueError as exc:
            require(str(exc)=="Unverified incoming melee","Unexpected rejection")
        else:
            raise ValueError("Comparison with incoming damage")
        results[key] = result
        print(key,result["gain"],flush=True)
    report.write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    replay(**vars(parser.parse_args()))
