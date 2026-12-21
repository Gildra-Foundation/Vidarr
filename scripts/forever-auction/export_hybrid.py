"""Reconcile main-hand controls with independent December proc registrations."""
import argparse
import hashlib
import json
from pathlib import Path

from export_mainhand_events import META, primary_check, native_check
from verify_december_effects import validate, RATES
from verify_dev_gear import require

CHECKS = {
    "release":"fb2c3816521a2c4e851a650e1af2e6b60f6e5ea74da0828596415b6d14764165",
    "comparison":"73c7b6798d082a7b2b45dd826ebaa00c62af3d5bc517b6975d3045b34192e248",
    "disabled":"42eeef9ad2c0d7b2bb2d951e236a8b3e0b6ebb36b1072076ea5ac3c7a485ae45",
}


def export(folder,december):
    reports = []
    for name,sha in CHECKS.items():
        raw = (december/(name+".json")).read_bytes()
        require(hashlib.sha256(raw).hexdigest()==sha,"Changed December comparison")
        reports.append(json.loads(raw))
    validate(*reports)
    def records(*files):
        rows = [json.loads(v) for key in files for v in (folder/(key+".jsonl")).read_text().splitlines()]
        lookup = {(r["spec"],r["id"]):r for r in rows}
        require(len(rows)==len(lookup),"Duplicate control")
        return lookup
    primary = records("events","soul-primary")
    native = records("native","soul-native")
    require(len(primary)==25 and len(native)==14,"Unexpected sample count")
    for old,on,off in zip(*(r["rows"] for r in reports)):
        r = primary[old["spec"],old["id"]]
        require(r["request"]==old["request"] and r["full"]==old["full"]==r["stripped"]==old["plain"]
                and (r["main"]>0)==(on["full"]!=off["full"]),"Different rotation or activation")
    rows = []
    positive = set()
    for (spec,i),r in sorted(primary.items()):
        if r["main"]:
            require((spec,i) not in native and (r["full"]==r["stripped"])==(i in RATES)
                    and r["samples"]==750 and r["slot"]==14,"Unexpected attacker")
            positive.add(i)
            continue
        b = native[spec,i]
        primary_check(dict(**r,positive=False),False)
        native_check(dict(**b,positive=False),False)
        require(r["item"]==b["item"],"Different catalog")
        rows.append([spec,i,b["item"],b["row"],b["trial"],b["after"]])
    require(len(rows)==14 and positive=={9467,11684,13408,14576},"Missing positive controls")
    (folder/"table.json").write_text(json.dumps(dict(**META,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("december",type=Path)
    export(**vars(parser.parse_args()))
