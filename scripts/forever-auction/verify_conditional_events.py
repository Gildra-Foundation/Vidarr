"""Measure registered main-hand effects on both casting and attacking profiles."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import locations
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_mainhand_events import SPECS, events
from verify_remaining_effects import placements

ITEMS = (7717,9418,9477,10758,10805,10847,11750,11816,12463,12592,13183,13361,
         13393,17780,17943,18324,276419)


RANGED = (3078,9412,18388,274425,274603)


HYBRID = (9467,11684,14576)


def measure(database,reference,probe,output,ranged=False,hybrid=False,soul=False):
    items = (13408,) if soul else HYBRID if hybrid else RANGED if ranged else ITEMS
    for folder in (reference,probe):
        require((folder/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    catalog = MarketCatalog.load(database)
    sources = {i:sorted([k,d["npcId"]] for k,z in locations().items() for d in z["drops"]
                        if d["id"]==i) for i in items}
    require(all(sources.values()),"Missing source")
    with (Reference(reference/"score") as direct, Reference(reference/"score-effect") as stripped,
          Reference(probe/"score-attack") as counted, output.open("x") as stream):
        for info,q in placements(catalog,items):
            spec,i = info["spec"],info["id"]
            slot = info["slot"]
            if q is None or (slot!=(16 if ranged and i!=274603 else 14)) or (not (ranged or hybrid or soul) and spec=="rogue-combat"):
                continue
            count = 750 if ranged or hybrid or soul or spec in SPECS else 96
            q["simOptions"] = dict(iterations=count,randomSeed="3241701",useLabeledRands=True)
            samples = direct.score(q)
            counters = events(counted,q,samples)
            clone = deepcopy(q)
            clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot]["id"] += 82000000
            clean = stripped.score(clone)
            require(len(samples)==len(clean)==count and min(samples+clean)>0,"Incomplete controls")
            row = dict(**info,**counters,request=digest(q),samples=count,item=digest(catalog.items[i]),
                       sources=sources[i],full=digest(samples),stripped=digest(clean),**paired(clean,samples,1))
            stream.write(json.dumps(row,allow_nan=False)+"\n")
            stream.flush()
            print(spec,i,counters["main"],counters["ranged"],samples==clean,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","reference","probe","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--ranged",action="store_true")
    mode.add_argument("--hybrid",action="store_true")
    mode.add_argument("--soul",action="store_true")
    measure(**vars(parser.parse_args()))
