"""Compare a new WoWSims catalog and two independent public loot feeds without publishing them."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from loot_catalog import VERIFIED
from observed_rates import build, NAMES, BASE
from review_december_catalog import raid_rows, drops
from review_missing_rates import item_counts, review
from verify_december_effects import read_candidate, CANDIDATE
from verify_dev_gear import require


def index(records):
    rows = {r["id"]:r for r in records}
    require(len(rows) == len(records), "Duplicate item identity")
    return rows


def catalog_diff(old, new, roster):
    a,b = index(old["items"]),index(new["items"])
    raids = list(raid_rows(new, roster))
    zones = {r["zone"] for r in raids if r["zone"]}
    return dict(added=[{k:b[i].get(k) for k in ("id","name","sources")} for i in sorted(b.keys()-a.keys())],
                removed=sorted(a.keys()-b.keys()),
                changedSources=sorted(i for i in a.keys() & b.keys() if a[i].get("sources")!=b[i].get("sources")),
                raids=raids, zoneDrops=[(i,r) for i,r in drops(new["items"]) if r.get("zoneId") in zones])


def counts(book, supplemental, manifest):
    expected = {(slug,str(r["npcId"])+"/"+str(r["id"])) for slug,z in manifest.items()
                if z["kind"]=="dungeon" for r in z["drops"]}
    dungeon = {(s,k) for s,v in book.items() for k in v["samples"]}
    individual = {(s,k) for s,v in supplemental.items() for k in v}
    require(dungeon <= expected and individual <= expected, "Unexpected item or boss")
    return dict(total=len(expected), dungeon=len(dungeon), individual=len(individual),
                overlap=len(dungeon & individual), covered=len(dungeon | individual),
                missing=sorted(expected - dungeon - individual))


def inspect(database, prior, checkout, pages, items):
    def git(*args):
        return subprocess.check_output(["git","-C",str(checkout),*args])
    rev = git("rev-parse","HEAD").decode().strip()
    require(re.fullmatch("[0-9a-f]{40}",rev),"Invalid revision")
    raw = git("show",rev+":assets/database/db.json")
    roster = json.loads(VERIFIED.with_name("raid-evidence.json").read_bytes())
    delta = catalog_diff(read_candidate(prior),json.loads(raw),roster)
    observed = build(pages)
    evidence = review(database,items)
    supplement = item_counts(evidence)
    baseline = VERIFIED.parents[2]/"apps/web/data/wow/forever"
    manifest = json.loads(VERIFIED.read_bytes())["sources"]
    hashes = {BASE+NAMES.get(s,s):hashlib.sha256((pages/(NAMES.get(s,s)+".html")).read_bytes()).hexdigest()
              for s in observed}
    return dict(previous=CANDIDATE,revision=rev,sha256=hashlib.sha256(raw).hexdigest(),
                url=f"https://github.com/wowsims/forever/blob/{rev}/assets/database/db.json",
                **delta, counts=counts(observed,supplement,manifest), pages=hashes,
                sameDungeons=observed==json.loads((baseline/"observed-rates.json").read_bytes()),
                sameItemCounts=supplement==json.loads((baseline/"item-counts.json").read_bytes()),
                itemEvidence=evidence)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","prior","checkout","pages","items","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    args=vars(parser.parse_args())
    out=args.pop("output")
    result=inspect(**args)
    out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    print(result["revision"],len(result["raids"]),len(result["zoneDrops"]),result["counts"]["covered"])
