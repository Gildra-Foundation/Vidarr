"""Check five reported raid-related items against the pinned Forever source records."""
import argparse
import json
from pathlib import Path

from loot_catalog import CATALOG_SHA256, MarketCatalog, VERIFIED, reconcile

SLOTS = {15138:16,15141:5,18403:11,18404:2,18406:12}


def verify(database):
    catalog=MarketCatalog.load(database)
    npcs={n["id"]:n for n in json.loads(database.read_bytes())["npcs"]}
    raid=json.loads(VERIFIED.read_bytes())["sources"]["onyxias-lair"]
    if raid["zoneId"]!=2159 or any(r["id"] in SLOTS for r in raid["drops"]):
        raise ValueError("Check raid zone or newly registered sources")
    controls=[]
    for item_id,slot in SLOTS.items():
        item=catalog.items[item_id]
        level=item["scalingOptions"]["0"]["ilvl"]
        row=dict(id=item_id,name={"en":item["name"]},boss="Onyxia",slot=slot,
                 itemLevel=level,level=item.get("reqLvl",0))
        result=reconcile(row,raid["zoneId"],catalog,npcs)
        sources=item["sources"]
        if result!="noDrop" or not sources:
            raise ValueError(f"Review new source for {item_id}: {result}")
        controls.append(dict(id=item_id,name=item["name"],itemLevel=level,sources=sources,result=result))
    return dict(catalog=CATALOG_SHA256,zone=2159,reported="https://wowforeverbis.com/raids/onyxias-lair/",
                controls=controls)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--database",required=True,type=Path)
    parser.add_argument("--report",required=True,type=Path)
    args=parser.parse_args()
    args.report.write_text(json.dumps(verify(args.database),indent=2,ensure_ascii=False)+"\n")
