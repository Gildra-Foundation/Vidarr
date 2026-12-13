"""Reconcile non-shooting and non-melee trials with active reference controls."""
import argparse
import json
from pathlib import Path

from export_mainhand_events import META
from verify_dev_gear import require


def export(folder):
    def records(key):
        rows = [json.loads(v) for v in (folder/(key+".jsonl")).read_text().splitlines()]
        lookup = {(r["spec"],r["id"]):r for r in rows}
        require(len(lookup)==len(rows),"Duplicate placement")
        return lookup
    events,native,saber = map(records,("events","native","saber"))
    active = set()
    rows = []
    for (spec,i),r in sorted(events.items()):
        hand = i==274603
        slot = "main_hand" if hand else "ranged"
        require(r["samples"]==750 and r["hits"]>0 and not r["clear"] and r["slot"]==(14 if hand else 16),
                "Invalid event control")
        if r["main" if hand else "ranged"]>0:
            require(r["full"]!=r["stripped"] and (spec,i) not in native and (spec,i) not in saber,
                    "Unexpected positive rotation")
            active.add((spec,i))
            continue
        b = (saber if hand else native)[spec,i]
        require(r["full"]==r["stripped"] and b["starts"]==750 and b["attempts"]==0 and b["item"]==r["item"]
                and b["restored"]==b["after" if hand else "full"]==b["observed" if hand else "weak"],
                "Unexpected effect or altered score")
        rows.append([spec,i,slot,b["item"],b["row"],b["trial"],b["restored"]])
    require(active=={("hunter-marksmanship",i) for i in (3078,9412,18388)} |
            {(s,274603) for s in ("rogue-combat","warrior-fury","paladin-retribution")}
            and len(native)==9 and len(saber)==3 and len(rows)==12,"Incomplete attack matrix")
    hit = json.loads((folder/"hit.json").read_bytes())
    require(len(hit)==3 and all(r["full"]==events[r["spec"],18388]["stripped"] and
            r["full"]==r["clean"] for r in hit),"Invalid hit control")
    light = json.loads((folder/"hit-control.json").read_bytes())
    require(light["high"]!=light["low"] and light["dpsPerUnit"]>1.96*light["standardError"],"No hit response")
    hunter = json.loads((folder/"hunter.json").read_bytes())
    require(hunter["starts"]==750 and hunter["attempts"]>=750 and hunter["direct"]!=hunter["reduced"],
            "Hunter did not shoot")
    (folder/"table.json").write_text(json.dumps(dict(**META,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    export(parser.parse_args().folder)
