"""Generate native comparison keys only after full, no-effect and stat injection controls."""
import argparse
import json
from pathlib import Path

from market_jobs import demos
from native_justice import PATCH
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from verify_defensive_events import validate
from verify_defensive_gear import EFFECTS
from verify_dev_gear import require


def build(folder):
    def read(name):
        return json.loads((folder/(name+".json")).read_bytes())
    original = read("proof")
    separate = read("separate")
    metadata = dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER)
    for report in (original,separate):
        require(all(report.get(k)==v for k,v in metadata.items()), "Different defensive revisions")
    separate_keys = {(r["spec"],r["slot"]) for r in read("channels") if not r["bonus"]}
    require(read("channels")==read("separate-channels") and len(separate_keys)==10
            and separate_keys=={(r["spec"],r["slot"]) for r in separate["rows"] if r["id"]==11669}
            and separate_keys=={(r["spec"],r["slot"]) for r in read("no-bonus") if r["full"]==r["removed"]},
            "Incomplete separate armor verification")
    rows = []
    effects = {}
    for r in original["rows"]+separate["rows"]:
        spec,ident,slot = r["spec"],r["id"],r["slot"]
        require(spec in demos() and tuple(r["effects"])==EFFECTS[ident]
                and r["samples"]==r["nativeSamples"]==750 and r["primary"]==r["stripped"]
                and r["after"]==r["injected"]==r["diagnostic"], "Changed defensive comparison")
        effects[spec,ident,slot] = r["primary"]
        if spec=="paladin-retribution" and ident==18351:
            continue
        rows.append([spec,ident,slot,r["row"],r["trial"],r["after"]])
    seen = set()
    for r in read("events"):
        key = r["spec"],r["id"],r["mode"]
        validate(*key,r["full"],r["stripped"])
        seen.add(key)
        if r["mode"]=="none":
            slot = {2:"shoulders",5:"wrist",11:"finger2",13:"trinket2"}[r["index"]]
            require(effects[r["spec"],r["id"],slot]==r["full"]["scores"], "Changed diagnostic")
    require(seen=={(s,i,m) for s in ("paladin-retribution","warrior-fury")
                   for i in EFFECTS for m in ("none","physical","fire")}
            and len(rows)==39 and len(effects)==40, "Incomplete defense domain")
    (folder/"table.json").write_text(json.dumps(dict(**metadata,rows=sorted(rows)),indent=2)+"\n")


def check_runtime(folder, database, bundle):
    from auctions import with_gear
    from calibrate import digest
    from native_loot import engine_id
    from native_reactive import measurements, checked_row
    from variants import MarketCatalog
    from verify_native_drops import controls

    catalog = MarketCatalog.load(database)
    presets = dict(controls(bundle,catalog))
    results = []
    for (spec,ident,slot),checks in measurements(True).items():
        engine,profile,gear,player = presets[spec]
        profile.update(iterations=750,duration=120,seed=3241701)
        trial = with_gear(engine,profile,gear | {slot:engine_id(engine,ident)})
        row, expected = checked_row(catalog,spec,engine,gear | {slot:ident},slot,trial,player.request["encounter"])
        require([digest(row),digest(trial),expected]==checks, "Runtime projection differs")
        results.append([spec,ident,slot,row["stats"]])
    require(len(results)==39, "Missing runtime placement")
    (folder/"runtime.json").write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    if args.database and args.bundle:
        check_runtime(args.folder,args.database,args.bundle)
    elif args.database or args.bundle:
        parser.error("Provide both --database and --bundle to verify projections")
    else:
        build(args.folder)
