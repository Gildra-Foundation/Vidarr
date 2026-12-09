"""Reproduce the dispel trinket measurements without a dispellable debuff."""
import argparse
import json
from pathlib import Path

from native_dispels import EYE, EYE_SPELL, project
from verify_active_defenses import SPECS
from verify_dev_gear import require
from verify_stationary import run


def export(folder):
    rows = []
    meta = None
    for spec in SPECS:
        profile = json.loads((folder/"profiles"/(spec+".json")).read_bytes())
        info = {k:v for k,v in profile.items() if k not in ("rows","skipped")}
        require(not profile["skipped"] and len(profile["rows"])==2 and (meta is None or meta==info),
                "Missing Smolderweb controls")
        meta = info
        for r in profile["rows"]:
            require(r["spec"]==spec and r["id"]==EYE and r["effects"]==[EYE_SPELL] and
                    r["sources"]==[["blackrock-spire",10596]] and r["samples"]==r["nativeSamples"]==750 and
                    r["primary"]==r["stripped"] and r["after"]==r["diagnostic"]==r["injected"],
                    "Changed Smolderweb control")
            rows.append([r[k] for k in ("spec","id","slot","item","row","trial","after")])
    require(len({tuple(r[:3]) for r in rows})==4,"Repeated slot")
    (folder/"table.json").write_text(json.dumps(dict(**meta,rows=sorted(rows)),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","reference","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    (args.folder/"profiles").mkdir(parents=True,exist_ok=True)
    for spec in SPECS:
        run(args.database,args.bundle,args.reference,args.probe,args.folder/"profiles"/(spec+".json"),
            [spec],effects={EYE:[EYE_SPELL]},convert=project)
    export(args.folder)
