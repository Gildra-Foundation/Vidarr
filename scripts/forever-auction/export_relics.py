"""Reconcile five placements with observed spell damage and empty-slot controls."""
import argparse
import json
from pathlib import Path
from statistics import mean

from native_relics import ITEMS, TOTEM
from verify_dev_gear import require


def export(folder):
    def read(name):
        return json.loads((folder/(name+".json")).read_bytes())
    shocks = read("shocks")
    require(len(shocks)==750,"Incomplete Shock samples")
    for a,b,x,y in shocks:
        require(len(x)==len(y)==3 and x[0]==x[2]==0 and all(abs(v*1.02-w)<1e-8 for v,w in zip(x,y))
                and abs(b-a-0.02*sum(x))<1e-8,"Unexpected Shock scaling")
    table = {}
    for key in ("primary","native"):
        rows = read(key)
        require(len(rows)==5 and {r["id"] for r in rows}==set(ITEMS),"Missing relic")
        for r in rows:
            i = r["id"]
            require(r["spec"]==ITEMS[i][0],"Unexpected specialization")
            if i==TOTEM:
                require(r["dpsPerUnit"]>3*r["standardError"]>0,"Unconfirmed shock")
                if key=="native":
                    require(abs(r["dpsPerUnit"]-mean(b-a for a,b,_,_ in shocks))<1e-9,"Different DPS")
            else:
                require(r["identicalFights"]==750 and r["dpsPerUnit"]==r["standardError"]==0,"Changed control")
            if key=="native":
                table[i] = [r[k] for k in ("trial","row","full","empty")]
    (folder/"table.json").write_text(json.dumps(table,indent=2,sort_keys=True)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    export(parser.parse_args().folder)
