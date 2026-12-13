"""Restrict passive translations to measured trials with zero swings in both engines."""
import argparse
import json
from pathlib import Path

from calibrate import digest
from export_mainhand_events import META, primary_check, native_check
from native_conditional_events import ITEMS, project
from variants import MarketCatalog
from verify_dev_gear import require
from verify_mainhand_events import SPECS


def export(database,folder):
    catalog = MarketCatalog.load(database)
    def read(name):
        data = [json.loads(v) for v in (folder/(name+".jsonl")).read_text().splitlines()]
        records = {(r["spec"],r["id"]):r for r in data}
        require(len(records)==len(data),"Duplicate control")
        return records
    events,native = read("events"),read("native")
    required = {key for key in events if key[0] in SPECS and key[1] in ITEMS}
    positives = {i for (spec,i),r in events.items() if spec in ("paladin-retribution","warrior-fury")
                 and r["main"]>0 and r["samples"]==96 and r["full"]!=r["stripped"]}
    require(required==set(native) and positives==set(ITEMS),"Missing proc or placement control")
    priest = json.loads((folder/"priest.json").read_bytes())
    ref = events["priest-shadow",17943]
    require(priest["full"]==priest["plain"]==ref["full"] and priest["request"]==ref["request"],
            "Armor control mismatch")
    rows = []
    for spec,i in sorted(required):
        a,b = events[spec,i],native[spec,i]
        primary_check(dict(**a,positive=False),False)
        if i==9477 and spec in ("mage-fire","warlock-destruction"):
            require(b.get("excluded")=="occupied off-hand","Unexpected off-hand")
            continue
        native_check(dict(**b,positive=False),False)
        require(a["item"]==b["item"]==digest(catalog.items[i]) and b["row"]==digest(project(catalog,i,spec)),
                "Changed item or translation")
        rows.append([spec,i,b["item"],b["row"],b["trial"],b["after"]])
    require(len(rows)==33 and {r[1] for r in rows}==set(ITEMS),"Incomplete matrix")
    (folder/"table.json").write_text(json.dumps(dict(**META,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    export(**vars(parser.parse_args()))
