"""Measure the Dire Maul off-hand pool with a legal one-handed hunter baseline."""
import argparse
import json
from pathlib import Path

from verify_expertise_search import body as hunter
from verify_ironweave_ranking import inputs, measure
from variants import MarketCatalog
from verify_dev_gear import FIELDS, check, require, run

CASES = {key:("hunter-marksmanship",15,"dire-maul",6) for key in ("hunter","elemental")}


def body(key):
    _,index,zone,_ = CASES[key]
    request = hunter(zone) | dict(slots=[index])
    if key=="elemental":
        request["profile"]["encounter"]["targets"][0]["mobType"] = "MobTypeElemental"
    return request


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--database",type=Path)
    parser.add_argument("--bundle",type=Path)
    args = parser.parse_args()
    if args.database and args.bundle:
        player,book = inputs("hunter",MarketCatalog.load(args.database),body)
        owned = [w for w in player.owned if 15 in player.eligible_slots(player.catalog.items[w.base])]
        require(len(owned)==1 and owned[0].base==6220,"Unexpected owned choices")
        gear = list(player.original)
        gear[15] = owned[0]
        require(not player.valid(gear) and player.receipt(gear,book,0) is None,"Duplicate item accepted")
        measure(args.database,args.bundle,args.folder/"complete.json",CASES,body)
    elif args.database or args.bundle:
        parser.error("Provide both --database and --bundle for offline measurement")
    else:
        for key in CASES:
            job = run(body(key))
            check(job["bestDps"],job)
            require(job["domainExhausted"] and job["visited"]==int(job["domainSize"])==7
                    and job["scored"]==6 and job["simulationFights"]==4500,"Expected one invalid duplicate")
            data = {k:job[k] for k in FIELDS+("visited","domainSize") if k in job}
            args.folder.mkdir(exist_ok=True,parents=True)
            (args.folder/(key+".json")).write_text(json.dumps(data,indent=2)+"\n")
            print(job["bestDps"]["changes"][0]["item"],job["bestDps"]["gain"])
