"""Reproduce the two plate profiles with empty, occupied and set-piece shoulders on DEV."""
import argparse
import math
from statistics import mean, stdev
from copy import deepcopy
import json
from pathlib import Path

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import demos, import_request
from native_loot import compare
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog, Variant
from verify_dev_gear import FIELDS, preset, require, run


def cases():
    for spec,old in (("warrior-fury",20057),("paladin-retribution",20058)):
        for mode,shoulder in (("empty",0),("worn",5254),("set",old)):
            doc = deepcopy(demos()[spec])
            gear = doc["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            gear[2] = {"id":shoulder} if shoulder else {}
            if mode=="set":
                gear[7] = {"id":old-16}
                gear[9] = {"id":old-9}
            yield spec.split("-")[0]+"-"+mode,spec,dict(profile=doc,mode="full",slots=[2],
                                                       source="loot",locations=["zul-farrak"])


def capture(out):
    out.mkdir(parents=True,exist_ok=True)
    for name,spec,request in cases():
        job = run(request)
        row = {k:job[k] for k in (*FIELDS,"setEffects","visited","domainSize") if k in job}
        (out/(name+".json")).write_text(json.dumps(row,indent=2)+"\n")
        print(name,job["scored"],[r["item"]["id"] for r in job["bestDps"]["changes"]],
              job["bestDps"]["gain"],job.get("native",{}).get("gain"),flush=True)


def verify(out, before, database, reference, native, live):
    require((reference/"WOWSIMS-REVISION").read_text().strip() == WOWSIMS, "Unexpected WoWSims")
    catalog = MarketCatalog.load(database)
    rows = []
    with Reference(reference/"score") as engine:
        for name, spec, request in cases():
            previous = json.loads((before/(name+".json")).read_bytes())
            require(previous["engineRevision"] == WOWSIMS and previous["source"] == "loot"
                    and previous["mode"] == "full" and previous["locations"] == request["locations"]
                    and previous["slots"] == [2] and previous["scored"] == previous["visited"] == 5
                    and previous["simulationFights"] == 3750 and previous["domainSize"] == "5"
                    and previous["domainExhausted"] and "setEffects" not in previous, "Wrong domain")
            profile = import_request(request["profile"])
            profile["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
            player = PlayerGear(profile, catalog)
            book = Buyouts([])
            add_drops(book, request["locations"], player.faction)
            require(player.valid(player.original), "Illegal baseline")
            scores = {0:engine.score(profile)}
            for ident in (9476, 14787, 14660, 274638):
                trial = deepcopy(profile)
                trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][2] = {"id":ident}
                equipped = PlayerGear(trial, catalog)
                require(Variant(ident) in book.drops and equipped.valid(equipped.original), "Illegal control")
                scores[ident] = engine.score(trial)
            best = max(scores, key=lambda i: mean(scores[i]))
            delta = [y-x for x,y in zip(scores[0], scores[best], strict=True)]
            w = previous["bestDps"]
            expected = [mean(scores[0]), mean(scores[best]), mean(delta), stdev(delta)/math.sqrt(750)]
            actual = [previous["baselineDps"], w["dps"], w["gain"], w["gainStandardError"]]
            require(len(delta) == 750 and all(abs(x-y)<1e-8 for x,y in zip(expected,actual,strict=True)),
                    "Different winner or uncertainty")
            target = previous.copy()
            if best:
                change, = w["changes"]
                require(change["item"] == {"id":best} and change["slot"] == "Shoulder"
                        and change["oldItem"] == player.original[2].proto() and change["acquisition"] == "loot"
                        and [s["npcId"] for s in change["sources"]] == [7272], "Wrong swap")
                native_result = compare(native, spec, player, book, w["changes"], winner=w, slots=[2], verify=True)
                target["native"] = json.loads(json.dumps(native_result))
                preset(target, spec, "bestDps", "native")
                require(previous["native"] == (target["native"] if name.endswith("-empty")
                                               else {"unsupported":True}), "Unexpected previous control")
            else:
                require(name.endswith("-set") and not w["changes"] and "native" not in previous, "Unexpected tie")
            if live:
                job = json.loads((out/(name+".json")).read_bytes())
                require(job["revision"] != previous["revision"] and job == target | {"revision":job["revision"]},
                        "DEV differs from direct replay")
            rows.append(dict(case=name, best=best, dps={i:mean(s) for i,s in scores.items()},
                             gain=mean(delta), native=target.get("native")))
            print(name, best, mean(delta), target.get("native",{}).get("gain"), flush=True)
    (out/"replay.json").write_text(json.dumps(rows, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--capture", action="store_true")
    for key in ("before", "database", "reference", "native"):
        parser.add_argument("--"+key, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.capture:
        capture(args.out)
    else:
        verify(args.out, args.before, args.database, args.reference, args.native, args.live)
