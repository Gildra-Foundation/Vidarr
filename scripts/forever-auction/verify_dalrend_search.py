"""Enumerate legal Blackrock Spire combinations without the search shortlist or its slot expansion."""
import argparse
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from statistics import mean

from auctions import Buyouts
from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import demos, import_request
from native_loot import compare
from player_gear import EMPTY, PlayerGear, Worn
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import FIELDS, check, require, run

SPEC = "warrior-fury"
CASES = {"finish":((5191,12939),[14],6), "main":((5191,5192),[14],6),
         "off":((12940,5192),[15],9), "pair":((5191,5192),[14,15],80)}


def body(label):
    ids, slots, _ = CASES[label]
    profile = deepcopy(demos()[SPEC])
    profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][14:16] = [{"id":i} for i in ids]
    return dict(profile=profile, source="loot", mode="full", locations=["blackrock-spire"], slots=slots)


def inputs(label, catalog):
    request = import_request(body(label)["profile"])
    request["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
    player = PlayerGear(request, catalog)
    book = Buyouts([])
    add_drops(book, ["blackrock-spire"], player.faction)
    return player, book


def capture(folder):
    folder.mkdir(exist_ok=True, parents=True)
    for label in CASES:
        job = run(body(label))
        data = {k:job[k] for k in FIELDS + ("visited","domainSize","setEffects","quickComparison") if k in job}
        (folder/(label+".json")).write_text(json.dumps(data,indent=2)+"\n")
        print(label, job["scored"], job["domainExhausted"], job["bestDps"]["gain"], flush=True)


def reference(args,catalog):
    require((args.reference/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS, "Wrong engine")
    result, samples = {}, {}
    with Reference(args.reference/"score") as engine:
        for label,(ids,slots,count) in CASES.items():
            player, book = inputs(label,catalog)
            possible = [{player.original[k]} for k in (14,15)]
            for k in slots:
                for v in book.drops:
                    if k in player.eligible_slots(catalog.items[v.base]):
                        possible[k-14].add(Worn(v.base,v.suffix))
                for w in player.original:
                    if w.base and k in player.eligible_slots(catalog.items[w.base]):
                        possible[k-14].add(w)
            if slots==[14,15]:
                possible[1].add(EMPTY)
            def fight(gear):
                # The four requests differ only in the two equipped hands.
                trial = deepcopy(player.request)
                trial["raid"]["parties"][0]["players"][0]["equipment"]["items"] = [w.proto() for w in gear]
                key = digest(trial)
                if key not in samples:
                    samples[key] = engine.score(trial)
                return samples[key]
            base = fight(player.original)
            rows = []
            for main,off in product(*map(sorted,possible)):
                gear = list(player.original)
                gear[14:16] = [main,off]
                if not player.valid(gear) or player.receipt(gear,book,0)!=(0,()):
                    continue
                scores = fight(gear)
                rows.append(dict(hands=[main.base,off.base], samples=digest(scores), dps=mean(scores), **paired(base,scores,1)))
            require(len(rows)==count, "Unexpected legal domain")
            winner = max((r for r in rows if r["dpsPerUnit"] > 1.96*r["standardError"]),key=lambda r:r["dps"])
            result[label] = dict(base=mean(base),winner=winner,rows=rows)
            print(label,len(rows),winner["hands"],winner["dpsPerUnit"],flush=True)
    (args.folder/"reference.json").write_text(json.dumps(dict(unique=len(samples),cases=result),indent=2)+"\n")


def verify(args,catalog):
    data=json.loads((args.folder/"reference.json").read_bytes())
    proof={}
    for label,(ids,slots,count) in CASES.items():
        player,book=inputs(label,catalog)
        old=json.loads((args.folder/"before"/(label+".json")).read_bytes())
        expected=data["cases"][label]
        win=old["bestDps"]
        check(win,old)
        hands=list(ids)
        for change in win["changes"]:
            slot={"MainHand":14,"OffHand":15}[change["slot"]]
            require(slot in slots and change["oldItem"]=={"id":hands[slot-14]}, "Locked slot changed")
            hands[slot-14]=change["item"]["id"]
        best=expected["winner"]
        require(hands==best["hands"] and abs(best["dpsPerUnit"]-win["gain"])<1e-8
                and abs(best["standardError"]-win["gainStandardError"])<1e-8
                and abs(expected["base"]-old["baselineDps"])<1e-8, "Unexpected winner")
        require(old["native"]=={"unsupported":True} and old["engineRevision"]==WOWSIMS, "Wrong prior release")
        if label in ("finish","main"):
            native=compare(args.bundle,SPEC,player,book,win["changes"],winner=win,slots=slots,verify=True)
            require(native["changes"]=={"main_hand":12940} and native["gain"]<0, "Different native comparison")
        else:
            native={"unsupported":True}
        if args.revision:
            current=json.loads((args.folder/"after"/(label+".json")).read_bytes())
            require(current["revision"]==args.revision!=old["revision"] and current["domainExhausted"]
                    and current["visited"]==int(current["domainSize"]) and current["scored"]==count
                    and current["simulationFights"]==count*750, "Incomplete DEV results")
            require(all(current[k]==old[k] for k in FIELDS if k not in
                    ("revision","domainExhausted","scored","simulationFights","native")) and
                    current["native"]==json.loads(json.dumps(native)), "Changed ranking or secondary result")
            effect=current.get("setEffects",{}).get("bestDps")
            if label=="finish":
                bonus=json.loads((args.folder/"bonus.json").read_bytes())["rows"][SPEC]
                require(effect["gained"]==[dict(id=41,name="Dal'Rend's Arms",count=2)] and not effect["lost"]
                        and abs(effect["gain"]-bonus["dpsPerUnit"])<1e-8, "Wrong set contribution")
            else:
                require(not effect,"Unexpected set bonus")
        proof[label]=dict(hands=hands,gain=win["gain"],native=native)
        print(label,hands,win["gain"],native.get("gain"),flush=True)
    name="replay" if args.revision else "preview"
    (args.folder/(name+".json")).write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("capture","reference","verify"))
    parser.add_argument("folder",type=Path)
    parser.add_argument("--revision")
    for option in ("database","reference","bundle"):
        parser.add_argument("--"+option,type=Path)
    args=parser.parse_args()
    if args.action=="capture":
        capture(args.folder)
    else:
        (reference if args.action=="reference" else verify)(args, MarketCatalog.load(args.database))
