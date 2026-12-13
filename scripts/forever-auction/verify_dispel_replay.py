"""Compare four stationary controls with a complete DEV pool and locked duplicate slots."""
import argparse
from copy import copy, deepcopy
import json
from pathlib import Path

from native_loot import compare
from player_gear import SLOTS
from variants import MarketCatalog
from verify_dev_gear import require
from verify_dispel_search import body, CASES, REJECTED
from verify_ironweave_ranking import inputs


def replay(database,bundle,folder,revision):
    catalog = MarketCatalog.load(database)
    results = {}
    pools = json.loads((folder/"complete.json").read_bytes())
    for i,(spec,zone,index,count) in CASES.items():
        player,book = inputs(i,catalog,body)
        ref = pools[str(i)]
        direct, = ref["rows"]
        prior = json.loads((folder/"before"/f"{i}.json").read_bytes())
        best = prior["bestDps"]
        require(direct["id"]==i and ref["rejected"]==REJECTED.get(i,[])
                and prior["locations"]==[zone] and prior["slots"]==[index] and prior["domainExhausted"]
                and prior["visited"]==int(prior["domainSize"])==count and prior["scored"]==2
                and prior["simulationFights"]==1500 and abs(ref["baseline"]-prior["baselineDps"])<1e-8
                and prior["revision"]=="db03d65c04341099b89e744656885c57fe7b40b0","Changed pool")
        swap = [dict(slot=SLOTS[index],item={"id":i})]
        result = compare(bundle,spec,player,book,swap,empty=True,verify=True)
        for key in ("tank","swing","profile"):
            altered = copy(player)
            altered.request = deepcopy(player.request)
            if key=="tank":
                altered.request["raid"]["tanks"] = [dict(type="Player",index=0)]
            elif key=="swing":
                altered.request["encounter"]["targets"][0]["swingSpeed"] = 2.5
            try:
                compare(bundle,spec,altered,book,swap,empty=True,seed=1 if key=="profile" else 3241701)
            except ValueError:
                continue
            raise ValueError("Unsupported profile accepted")
        if i==273089:
            change, = best["changes"]
            require(ref["winner"]==i and change["item"]=={"id":i} and change["oldItem"]=={}
                    and [s["npcId"] for s in change["sources"]]==[3670]
                    and abs(best["gain"]-direct["dpsPerUnit"])<1e-8
                    and prior["native"]=={"unsupported":True},"Wrong waist result")
            prior["native"] = result
        else:
            require(ref["winner"] is None and best["gain"]==0 and best["changes"]==[]
                    and direct["identicalFights"]==750 and "native" not in prior,"Zero gain upgrade")
        if revision:
            prior["revision"] = revision
            require(prior==json.loads((folder/"after"/f"{i}.json").read_bytes()),"Different live result")
        results[i] = result
        print(i,result["gain"],flush=True)
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    replay(**vars(parser.parse_args()))
