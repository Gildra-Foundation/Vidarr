"""Measure primary spell metrics only for differences identified by the batch controls."""
import argparse
import json
from pathlib import Path
import subprocess

from calibrate import digest
from variants import MarketCatalog
from verify_dev_gear import require
from verify_effect_batch import choose
from verify_native_drops import controls


def measure(database,bundle,reference,folder):
    catalog=MarketCatalog.load(database)
    profiles=dict(controls(bundle,catalog))
    results={}
    for path in sorted((folder/"ref").glob("*.json")):
        row=json.loads(path.read_bytes())
        if row["primary"]==row["stripped"]:
            continue
        i=row["id"]
        spec,index,q=choose(i,catalog,profiles)
        require(spec==row["spec"] and index==row["index"] and digest(q)==row["request"],"Different trial")
        proc=subprocess.run([reference/"score-pair-batch"],input=json.dumps(q)+"\n",text=True,
                            capture_output=True,check=True,timeout=240)
        require(digest(json.loads(proc.stdout)["scores"])==row["primary"],"Counter changed damage")
        data=json.loads(proc.stderr)
        results[i]=data
        print(i,[(k,len(v or [])) for k,v in data.items()],flush=True)
    require(set(results)=={11750,13937,17780,22268,274609,280032,280071},"Different active effects")
    (folder/"primary-events.json").write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","reference","folder"):
        parser.add_argument("--"+key,type=Path,required=True)
    measure(**vars(parser.parse_args()))
