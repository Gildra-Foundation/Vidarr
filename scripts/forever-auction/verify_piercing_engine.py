"""Compare unaffected builds and refuse malformed inputs in the actual native binary."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest, Scorer
from native_loot import catalog_data
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls


def verify(database,baseline,bundle):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle,catalog))
    stable, refused = {}, []
    with Scorer(baseline) as old, Scorer(bundle) as current:
        for spec,(engine,profile,_,_) in profiles.items():
            if spec.endswith("-orc-control"):
                continue
            profile.update(iterations=750,duration=120,seed=3241701)
            previous = old.score(engine,profile)
            result = current.score(engine,profile)
            require(result==previous and "piercing" not in result, "Unchanged preset drifted")
            stable[spec] = digest(result)
            print("MATCH",spec,flush=True)
    records = {r["id"]:r for r in json.loads((bundle/"data/items.json").read_bytes())["items"]}
    for spec,amounts in [("mage-fire",[0]),("mage-fire",[-1]),("mage-fire",[True]),
                         ("mage-fire",["6"]),("mage-fire",[6.5]),("mage-fire",[9]),
                         ("mage-fire",[2,3]),("priest-shadow",[6])]:
        engine,profile,gear,_ = profiles[spec]
        rows = [deepcopy(records[gear[k]]) | {"gildraSpellPiercing":amount}
                for k,amount in zip(("finger1","finger2"),amounts)]
        with catalog_data(bundle,engine,{r["id"] for r in rows},rows) as data, Scorer(bundle,data) as scorer:
            try:
                scorer.score(engine,profile)
            except ValueError as exc:
                require("piercing" in str(exc),"Unrelated engine rejection")
                refused.append([spec,amounts,str(exc)])
            else:
                raise ValueError("Malformed input accepted")
    require(len(stable)==9 and len(refused)==8,"Missing checks")
    return dict(stable=stable,refused=refused)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","baseline","bundle","report"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = vars(parser.parse_args())
    args.pop("report").write_text(json.dumps(verify(**args),indent=2)+"\n")
