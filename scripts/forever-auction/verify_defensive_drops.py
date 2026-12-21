"""Reproduce the two defensive armor rows and the faction-specific shields."""
import argparse
import json
from pathlib import Path
import subprocess

from market_jobs import demos
import native_reactive
import native_shields
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_hand_armor import primary
from verify_stationary import run



def measure(database,bundle,reference,probe,stats,folder):
    profiles = folder/"profiles"
    profiles.mkdir(parents=True,exist_ok=True)
    records = []
    for spec in sorted(demos()):
        effects = {6629:[1291698]}
        if spec=="warrior-fury":
            effects[6907] = [1292692]
        path = profiles/(spec+".json")
        run(database,bundle,reference,probe,path,[spec],effects=effects,convert=native_reactive.project)
        data = json.loads(path.read_bytes())
        require(not data.pop("skipped"),"Missing defensive placement")
        for r in data.pop("rows"):
            records.append([r[k] for k in ("spec","id","slot","row","trial","after")])
    require(len(records)==10,"Changed defensive domain")
    table = json.dumps(dict(**data,rows=sorted(records)),indent=2)+"\n"
    require(table.encode()==native_reactive.HIDE_TABLE.read_bytes(),"Changed defensive table")
    (folder/"native-hide.json").write_text(table)
    for i,record in native_shields.RECORDS.items():
        spec = record["spec"]
        path = profiles/("shield-"+spec+".json")
        run(database,bundle,reference,probe,path,[spec],effects={i:record["effects"]},convert=native_shields.project)
        row, = json.loads(path.read_bytes())["rows"]
        require(all(row[k]==v for k,v in record.items()),"Different shield evidence")
    with (subprocess.Popen([stats/"stats"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as fields,
          Reference(reference/"score") as direct):
        a = primary(fields,direct,"warrior-fury",MarketCatalog.load(database),6907,"chest",40)
        require(a["field"]==a["bonus"]==a["ordinary"]==40
                and a["fullScores"]==a["minusBonusScores"]==a["minusOrdinaryScores"],"Changed armor contribution")
        (folder/"armor.json").write_text(json.dumps(a,indent=2))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","reference","probe","stats","folder"):
        parser.add_argument("--"+key,type=Path,required=True)
    measure(**vars(parser.parse_args()))
