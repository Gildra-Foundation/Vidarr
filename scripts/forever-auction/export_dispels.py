"""Rebuild the approved stationary placement table from independent comparison batches."""
import argparse
import json
from pathlib import Path

from market_jobs import demos
from native_justice import PATCH
from native_regen import REVISIONS
from native_dispels import EFFECTS, HASHES, TRINKETS
from native_utility import ENCOUNTER
from verify_dev_gear import require

META = dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER)


def export(inputs,*,trinkets=False):
    effects = TRINKETS if trinkets else EFFECTS
    rows = {}
    skipped = []
    for path in inputs:
        data = json.loads(path.read_bytes())
        require(all(data.get(k)==v for k,v in META.items()),"Different simulator inputs")
        skipped.extend(data["skipped"])
        for r in data["rows"]:
            key = r["spec"],r["id"],r["slot"]
            require(key not in rows and r["item"]==HASHES[r["id"]] and r["effects"]==list(effects[r["id"]]) and r["sources"]
                    and r["samples"]==r["nativeSamples"]==750 and r["primary"]==r["stripped"]
                    and r["diagnostic"]==r["after"]==r["injected"],"Different control scores")
            rows[key] = [*key,r["item"],r["row"],r["trial"],r["after"]]
    all_specs = set(demos())
    if trinkets:
        expected = {(s,i,slot) for s in all_specs for i in TRINKETS
                    if i==18370 or s in ("rogue-combat","warrior-fury")
                    for slot in ("trinket1","trinket2")}
        require(rows.keys()==expected and not skipped,"Changed trinket controls")
        return dict(**META,rows=[rows[key] for key in sorted(rows)])
    expected = {(spec,i,slot) for spec in all_specs for i,slots in
                [(17744,("trinket1","trinket2")),(273839,("finger1","finger2")),(273089,("waist",))]
                for slot in slots}
    expected |= {(s,273293,"wrist") for s in ("hunter-marksmanship","paladin-retribution","warrior-fury")}
    require(rows.keys()==expected and skipped==[
        ["shaman-elemental",273293,"wrist","Unverified set definition or equipment"]],
        "Changed stationary controls or set exclusions")
    return dict(**META,rows=[rows[key] for key in sorted(rows)])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("inputs",nargs="+",type=Path)
    parser.add_argument("--trinkets",action="store_true")
    args = parser.parse_args()
    args.output.write_text(json.dumps(export(args.inputs,trinkets=args.trinkets),indent=2)+"\n")
