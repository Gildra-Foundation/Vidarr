from pathlib import Path
import json
from native_quiet import ITEMS,MELEE,RANGED,project,REVISIONS,PATCH,ENCOUNTER
from verify_dev_gear import require
from variants import MarketCatalog

def export(folder,database):
    catalog=MarketCatalog.load(database)
    rows=[]
    for i in sorted(ITEMS):
        a,b=[json.loads((folder/s/f"{i}.json").read_bytes()) for s in ("ref","native")]
        require(a["id"]==b["id"]==i and a["spec"]==b["spec"] and a["slot"]==b["slot"]
                and a["item"]==b["item"]==digest(catalog.items[i]) and a["sources"]
                and a["samples"]==a["identicalFights"]==b["starts"]==750
                and a["primary"]==a["stripped"] and b["after"]==b["observed"]==b["restored"],
                f"Different scores for {i}")
        if i in MELEE:
            require(a["main"]==b["attempts"]==0 and b["weak"]==b["after"] and a["slot"]=="main_hand",
                    f"Melee attempts for {i}")
        elif i in RANGED:
            require(a["ranged"]==0 and b["weak"]==b["after"] and a["slot"]=="ranged",f"Shots for {i}")
        else:
            require(i==9458 and a["slot"]=="off_hand","Unexpected shield")
        projected=project(catalog,i,{b["slot"]:i})
        require(digest(projected)==b["row"],f"Projection changed for {i}")
        rows.append([b[k] for k in ("spec","id","slot","item","row","trial","after")])
    data=dict(**REVISIONS,patch=PATCH,encounter=ENCOUNTER,rows=sorted(rows))
    (folder/"native-quiet.json").write_text(json.dumps(data,indent=2)+"\n")

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="Require matching controls for every accepted attack profile.")
    parser.add_argument("--folder",type=Path,required=True)
    parser.add_argument("--database",type=Path,required=True)
    export(**vars(parser.parse_args()))
