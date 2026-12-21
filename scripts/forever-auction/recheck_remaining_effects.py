"""Repeat a deterministic legal placement for each registered effect with no observed change."""
import argparse
import json
from pathlib import Path

from calibrate import digest, paired
from inventory import WOWSIMS
from picker_effects import OUTPUT
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_remaining_effects import pool, placements


def select(folder,sources):
    registry = json.loads(OUTPUT.read_bytes())
    require(registry["engine"]==WOWSIMS and registry["catalog"]==CATALOG_SHA256,"Wrong registry")
    candidates = sources.keys()-set(registry["unverified"])
    matched = set()
    for part in (0,1):
        with (folder/f"part{part}.jsonl").open() as stream:
            meta = json.loads(next(stream))
            require(meta["part"]==part and meta["iterations"]==32 and meta["reference"]==WOWSIMS,"Wrong screen")
            for line in stream:
                row = json.loads(line)
                if "excluded" not in row:
                    matched.add(row["id"])
                    if row["full"]!=row["stripped"]:
                        candidates.discard(row["id"])
    require(matched==sources.keys(),"Incomplete screen")
    return candidates


def run(database,bundle,folder,report):
    catalog = MarketCatalog.load(database)
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Wrong reference")
    sources = pool(folder/"remaining.csv",catalog)
    ids = select(folder,sources)
    require(len(ids)==23,"Changed recheck group")
    with Reference(bundle/"score") as direct,Reference(bundle/"score-effect") as probe,report.open("x") as stream:
        for info,q in placements(catalog,{i:sources[i] for i in ids}):
            if q is None or info["id"] not in ids:
                continue
            ids.remove(info["id"])
            q["simOptions"] = dict(iterations=750,randomSeed="9241701",useLabeledRands=True)
            full = direct.score(q)
            require(full==probe.score(q) and min(full)>0,"Changed primary result")
            request = digest(q)
            q["raid"]["parties"][0]["players"][0]["equipment"]["items"][info["slot"]]["id"] += 82000000
            stripped = probe.score(q)
            require(min(stripped)>0,"Invalid stripped trial")
            row = info | dict(request=request,full=digest(full),stripped=digest(stripped),**paired(stripped,full,1))
            stream.write(json.dumps(row,separators=(",",":"),allow_nan=False)+"\n")
            stream.flush()
    require(not ids,"Missing registered effect controls")
    print("PASS")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    run(**vars(parser.parse_args()))
