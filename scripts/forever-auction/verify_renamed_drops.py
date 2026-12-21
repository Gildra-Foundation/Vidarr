"""Reconcile corrected Forever names against item pages and the independent boss tables."""
import argparse
import hashlib
import json
from pathlib import Path

from dungeon_crosscheck import BASE as PLAYFULLS, page_rows
from dungeon_evidence import extract
from loot_catalog import HERE, TABLE, ZONES, reconcile
from variants import MarketCatalog

OUTPUT=HERE/"renamed-drops.json"
PREVIOUS={12709:"Finkle's Skinner",22403:"Diana's Pearl Necklace"}


def verify(database,pages,bosses):
    catalog=MarketCatalog.load(database)
    npcs={r["id"]:r for r in json.loads(database.read_bytes())["npcs"]}
    rows=[]
    for slug,data in json.loads(TABLE.read_bytes()).items():
        for row in data["loot"]:
            ident=row["id"]
            if ident not in PREVIOUS:
                continue
            raw=(pages/f"{ident}.html").read_bytes()
            proof=extract(raw,slug,row,catalog,npcs)
            match=reconcile(row,ZONES[slug],catalog,npcs)
            name=catalog.items[ident]["name"]
            source=page_rows(bosses,slug)
            if (not proof or not isinstance(match,dict) or proof["npcId"]!=match["npcId"]
                    or row["name"]["en"]!=name or row["boss"]!=proof["boss"]
                    or source.count((row["boss"],ident,name))!=1):
                raise ValueError(f"Unconfirmed Forever item or boss for {ident}")
            rows.append(dict(**proof,name=name,previousName=PREVIOUS[ident],playfulls=PLAYFULLS+slug,
                             bossTableSHA256=hashlib.sha256(json.dumps(source,separators=(",",":")).encode()).hexdigest()))
    if sorted(r["id"] for r in rows)!=sorted(PREVIOUS):
        raise ValueError("Missing or repeated correction")
    return rows


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","pages","bosses"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    records=verify(args.database,args.pages,args.bosses)
    if args.write:
        OUTPUT.write_text(json.dumps(records,ensure_ascii=False,indent=2)+"\n")
    elif records!=json.loads(OUTPUT.read_bytes()):
        raise SystemExit("Renamed item evidence changed")
    print("Confirmed",len(records),"renamed items and their exact bosses")
