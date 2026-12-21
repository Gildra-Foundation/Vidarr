"""Require real blocks, incoming hits and damaging poison before exporting quiet controls."""
import argparse
import json
from pathlib import Path

from export_mainhand_events import META
from verify_dev_gear import require
from verify_shield_events import CLAW, SHIELDS


def validate(active,spell):
    full,clean = active["full"],active["clean"]
    require(not clean["damage"] and full["damage"].get(spell,0)>0 and full["scores"]!=clean["scores"],
            "No independent proc damage")
    if active["attacking"]:
        require(min(full["enemyDamage"],clean["enemyDamage"])>0 and min(full["blocks"],clean["blocks"])>0,
                "No enemy attack or block")


def export(folder):
    events = {(r["spec"],r["id"],r["attacking"]):r for r in map(json.loads,(folder/"events.jsonl").read_text().splitlines())}
    native = {r["id"]:r for r in map(json.loads,(folder/"native.jsonl").read_text().splitlines())}
    require(len(events)==9 and set(native)==set(SHIELDS)|{CLAW},"Incomplete off-hand controls")
    for spec in ("rogue-combat","warrior-fury"):
        validate(events[spec,CLAW,False],"21952")
    rows = []
    for i,r in sorted(native.items()):
        spec = "hunter-marksmanship" if i==CLAW else "warrior-fury"
        quiet = events[spec,i,False]
        full = quiet["full"]
        require(full==quiet["clean"] and not any(full[k] for k in ("enemyDamage","blocks","damage"))
                and (full["taken"]>0)==(i==CLAW)
                and r["item"]==quiet["item"] and r["spec"]==spec and r["starts"]==750
                and (r["attempts"]==0)==(i==CLAW) and r["full"]==r["restored"]==r["observed"],
                "Unexpected off-hand contribution")
        if i in SHIELDS:
            validate(events[spec,i,True],SHIELDS[i])
        rows.append([spec,i,r["item"],r["row"],r["trial"],r["full"]])
    (folder/"table.json").write_text(json.dumps(dict(**META,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    export(parser.parse_args().folder)
