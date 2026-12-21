"""Cross-check both simulators and visible winners without inheriting Classic gear."""
import argparse
import json
from pathlib import Path

from market_search import domains
from native_loot import compare
from native_relics import TOTEM
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require
from verify_ironweave_ranking import inputs
from verify_relic_search import RELICS, ZONES


def replay(database,bundle,folder,revision):
    catalog = MarketCatalog.load(database)
    rows = {}
    primary = {r["id"]:r for r in json.loads((folder/"primary.json").read_bytes())}
    secondary = {r["id"]:r for r in json.loads((folder/"native.json").read_bytes())}
    for i,zone in ZONES.items():
        spec = RELICS[i]
        player,book = inputs(None,catalog,lambda _:dict(profile=control(spec,16),locations=[zone]))
        require([v.base for v in domains(player,book,[16],0)[16]]==[0,i],"Unexpected relic choices")
        result = compare(bundle,spec,player,book,[dict(slot="Ranged",item=dict(id=i))],empty=True,verify=True)
        require(result["changes"]=={"relic":i} and result["emptySlots"]==["relic"]
                and abs(result["gain"]-secondary[i]["dpsPerUnit"])<1e-8,"Different native result")
        prior = json.loads((folder/"before"/f"{i}.json").read_bytes())
        require(prior["revision"]=="fbd9347aac0a118bf143a9ecd675a4d6a44c11de"
                and prior["locations"]==[zone] and prior["slots"]==[16] and prior["foreignGuestHTTP"]==404
                and prior["simulationFights"]==1500 and prior["domainExhausted"]
                and abs(prior["bestDps"]["gain"]-primary[i]["dpsPerUnit"])<1e-8,"Wrong primary search")
        if i==TOTEM:
            require(prior["native"]=={"unsupported":True} and result["gain"]>3*result["standardError"]
                    and [s["npcId"] for s in prior["bestDps"]["changes"][0]["sources"]]==[9938],"Wrong totem")
            prior["native"] = result
        else:
            require(result["gain"]==0 and prior["bestDps"]["changes"]==[] and "native" not in prior,
                    "Zero gain suggested")
        if revision:
            prior["revision"] = revision
            require(prior==json.loads((folder/"after"/f"{i}.json").read_bytes()),"Unexpected DEV result")
        rows[i] = result
        print(i,result["gain"],flush=True)
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    replay(**vars(parser.parse_args()))
