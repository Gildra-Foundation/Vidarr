"""Rebuild exact native placements only after active and inactive controls pass."""
import argparse
import json
from pathlib import Path
from export_stationary import META
from native_reactive import EFFECTS, ITEMS
from verify_dev_gear import require

SPECS = ("paladin-retribution","warrior-fury")
SLOTS = {18326:"hands",276742:"waist",274651:"chest"}


def export(data, incoming):
    require(all(data[k]==v for k,v in META.items()),"Different simulator inputs")
    controls = {(spec,i,shield) for spec in SPECS for i in ITEMS
                for shield in ([False,True] if i==276742 else [False])}
    for r in incoming:
        spec,i,shield = r["spec"],r["id"],r["shield"]
        require(type(shield) is bool and (spec,i,shield) in controls,"Unexpected tank control")
        controls.remove((spec,i,shield))
        active = i==18326 or shield or (i==274651 and spec=="paladin-retribution")
        require((r["full"]!=r["stripped"] and 0<=r["identicalFights"]<750) if active else
                (r["full"]==r["stripped"] and r["identicalFights"]==750 and r["dpsPerUnit"]==0),
                "Unexpected incoming effect")
    require(not controls and data["skipped"]==[["warrior-fury",18326,"hands","Unverified set definition or equipment"]],
            "Missing tank control or changed set exclusion")
    expected = {(spec,i,SLOTS[i]) for spec in SPECS for i in ITEMS} - {("warrior-fury",18326,"hands")}
    rows = []
    for r in data["rows"]:
        key = r["spec"],r["id"],r["slot"]
        require(key in expected and r["effects"]==list(EFFECTS[r["id"]]) and r["item"]==ITEMS[r["id"]]
                and r["samples"]==r["nativeSamples"]==750 and r["primary"]==r["stripped"] and
                r["after"]==r["diagnostic"]==r["injected"],"Different control scores")
        expected.remove(key)
        rows.append([*key,r["row"],r["trial"],r["after"]])
    require(not expected,"Missing native placements")
    return dict(**META,rows=sorted(rows))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("proof","incoming","output"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args()
    table = export(json.loads(args.proof.read_bytes()),json.loads(args.incoming.read_bytes()))
    args.output.write_text(json.dumps(table,indent=2)+"\n")
