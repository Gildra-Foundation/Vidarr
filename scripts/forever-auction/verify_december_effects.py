"""Compare the pinned and December 8 simulators without changing DEV inputs."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from statistics import mean

from calibrate import digest, paired
from inventory import WOWSIMS
from market_jobs import demos, import_request
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_remaining_effects import placements

CANDIDATE = "9d41fb062cec6ed1998a20ab24d83f02e7c7772e"
DATABASE = "52fb54e020eccc2d2e5cab6fdba77bdd044501bb393be03c984e1c8ddb71b7f3"
RATES = {13408:(17506,1.85,3),14576:(18656,1.95,1)}


def read_candidate(path):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==DATABASE,"Unexpected comparison database")
    return json.loads(raw)


def verify_change(old,new):
    for i,(spell,ppm,status) in RATES.items():
        updated = deepcopy(old.items[i])
        effect, = [e for e in updated["itemEffects"] if e["buffId"]==spell]
        require(effect["proc"]=={} and "procRate" not in updated,"Already registered")
        effect["proc"] = {"ppm":ppm}
        updated["procRate"] = dict(kind=1,status=status,rate=ppm)
        require(updated==new.items[i],"Additional item changes")


def run(database,candidate,release,comparison,report,part):
    old = MarketCatalog.load(database)
    raw = read_candidate(candidate)
    new = MarketCatalog(raw["items"],raw["randomSuffixes"],raw["enchants"])
    verify_change(old,new)
    isolated = part=="isolated"
    bundle,revision = (release,WOWSIMS) if part=="release" or isolated else (comparison,CANDIDATE)
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==revision,"Wrong comparison revision")
    if part!="release" and not isolated:
        require((bundle/"COMPARISON-MODE").read_text().strip()==("--disabled" if part=="disabled" else "comparison"),
                "Wrong comparison build mode")
    rows = []
    binary = "score-pair" if isolated else "score"
    with Reference(bundle/binary) as direct, Reference(bundle/(binary+"-effect")) as probe:
        def score(q):
            values = direct.score(q)
            require(values==probe.score(q) and len(values)==750 and min(values)>0,"Different probe")
            return values
        for info,q in placements(old,RATES):
            if not q:
                continue
            require(info["slot"]==14 and not info["clear"],"Wrong placement")
            q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            full = score(q)
            clone = deepcopy(q)
            clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][14]["id"] += 82000000
            plain = probe.score(clone)
            require(min(plain)>0,"Invalid clone")
            row = info | dict(request=digest(q),full=digest(full),plain=digest(plain),mean=mean(full),
                              **paired(plain,full,1))
            rows.append(row)
            print(info["spec"],info["id"],row["dpsPerUnit"],flush=True)
        results = []
        for ident in (14576,13408,0,280068):
            q = import_request(deepcopy(demos()["rogue-combat"]))
            q["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            q["raid"]["parties"][0]["players"][0]["equipment"]["items"][14] = {"id":ident} if ident else {}
            results.append((ident,score(q)))
        swaps = [dict(old=i,base=digest(v),trial=digest(results[-1][1]),**paired(v,results[-1][1],1))
                 for i,v in results[:-1]]
    require(len(rows)==11,"Different placement count")
    result = dict(revision=revision,catalog=CATALOG_SHA256 if part=="release" or isolated else DATABASE,
                  samples=750,rows=rows,swaps=swaps)
    if isolated:
        result.update(offlineOnly=True,source=CANDIDATE,pairRates=RATES,
                      binary=hashlib.sha256((bundle/binary).read_bytes()).hexdigest())
    report.write_text(json.dumps(result,indent=2)+"\n")


def validate(release, comparison, disabled):
    for report, revision, catalog in [(release,WOWSIMS,CATALOG_SHA256),
                                      (comparison,CANDIDATE,DATABASE),(disabled,CANDIDATE,DATABASE)]:
        require((report["revision"],report["catalog"],report["samples"])==(revision,catalog,750),
                "Wrong source or iteration count")
        require(len(report["rows"])==11 and [s["old"] for s in report["swaps"]]==[14576,13408,0],
                "Missing comparison cases")
    seen = set()
    for old,on,off in zip(release["rows"],comparison["rows"],disabled["rows"]):
        identity = on["spec"],on["id"]
        require(identity not in seen and on["id"] in RATES, "Unexpected placement")
        seen.add(identity)
        for row in (old,off):
            require(all(row[k]==on[k] for k in ("spec","id","slot","clear","request")), "Changed profile")
            require(row["full"]==row["plain"] and row["identicalFights"]==750 and
                    row["dpsPerUnit"]==row["standardError"]==0, "Unexpected control effect")
        require(on["plain"]==off["plain"], "Other scoring differences")
        if on["spec"] in ("rogue-combat","warrior-fury","paladin-retribution"):
            require(on["full"]!=off["full"] and on["dpsPerUnit"]>3*on["standardError"], "Unresolved effect")
        else:
            require(on["full"]==off["full"] and on["identicalFights"]==750, "Unexpected effect")
    for on,off in zip(comparison["swaps"],disabled["swaps"]):
        require(on["trial"]==off["trial"] and on["dpsPerUnit"]>3*on["standardError"], "Changed winner")
        if not on["old"]:
            require(on==off, "Empty control changed")
        else:
            require(on["base"]!=off["base"] and on["dpsPerUnit"]<off["dpsPerUnit"], "Missing effect")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","candidate","release","comparison","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--part",choices=("release","comparison","disabled","isolated"),required=True)
    run(**vars(parser.parse_args()))
