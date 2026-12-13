"""Rebuild the approved stationary placement table from independent comparison batches."""
import argparse
import json
from pathlib import Path

from market_jobs import demos
from native_justice import PATCH
from native_regen import REVISIONS
from native_stationary import EFFECTS
from native_utility import ENCOUNTER
from verify_dev_gear import require

META = dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER)


def export(inputs):
    rows = {}
    skipped = []
    for path in inputs:
        data = json.loads(path.read_bytes())
        require(all(data.get(k)==v for k,v in META.items()),"Different simulator inputs")
        skipped.extend(data["skipped"])
        for r in data["rows"]:
            key = r["spec"],r["id"],r["slot"]
            require(key not in rows and r["effects"]==list(EFFECTS[r["id"]]) and r["sources"]
                    and r["samples"]==r["nativeSamples"]==750 and r["primary"]==r["stripped"]
                    and r["diagnostic"]==r["after"]==r["injected"],"Different control scores")
            rows[key] = [*key,r["item"],r["row"],r["trial"],r["after"]]
    all_specs = set(demos())
    leather = all_specs-{"mage-fire","priest-shadow","warlock-destruction"}
    expected = {(s,5199,"legs") for s in leather-{"druid-balance","shaman-elemental"}}
    expected |= {(s,18308,"head") for s in leather}
    expected |= {(s,7720,"head") for s in all_specs-{"warlock-destruction"}}
    expected |= {(s,273084,"back") for s in all_specs}
    require(rows.keys()==expected and len(skipped)==3 and {tuple(x[:3]) for x in skipped}==
            {("druid-balance",5199,"legs"),("shaman-elemental",5199,"legs"),("warlock-destruction",7720,"head")}
            and all(x[3]=="Unverified set definition or equipment" for x in skipped),"Changed set exclusions")
    return dict(**META,rows=[rows[key] for key in sorted(rows)])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("inputs",nargs="+",type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(export(args.inputs),indent=2)+"\n")
