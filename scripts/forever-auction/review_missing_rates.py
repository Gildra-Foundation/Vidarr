"""Audit every fixed route absent from the pinned dungeon rate table against per-item pages."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from dungeon_evidence import creatures,item_document
from loot_catalog import VERIFIED,key
from variants import MarketCatalog



def observations(doc,slug,drop):
    found={}
    for npc,row,entries in creatures(doc,"/forever/dungeons/"+slug):
        if (npc!=drop["npcId"] or key(row.get("name"))!=key(drop["boss"]) or
                set(row.get("friendly",[]))!=set(drop.get("friendly",[])) or not isinstance(entries,list)):
            continue
        for e in entries:
            by=e.get("by")
            if by not in ("neverff","recorder"):
                continue
            seen,trials=e.get("seen"),e.get("trials")
            if type(seen) is not int or type(trials) is not int or not 0<seen<=trials:
                raise ValueError("Invalid sample counts")
            if found.setdefault(by,[seen,trials])!=[seen,trials]:
                raise ValueError("Conflicting sample counts")
    return found


def review(database,pages):
    RATES=Path(__file__).resolve().parents[2]/"apps/web/data/wow/forever/observed-rates.json"
    catalog=MarketCatalog.load(database)
    book=json.loads(RATES.read_bytes())
    sources=json.loads(VERIFIED.read_bytes())["sources"]
    rows=[]
    for slug,source in sources.items():
        if source["kind"]!="dungeon":
            continue
        for drop in source["drops"]:
            ident,npc=drop["id"],drop["npcId"]
            if f"{npc}/{ident}" in book[slug]["samples"]:
                continue
            raw=(pages/f"{ident}.html").read_bytes()
            url,doc=item_document(raw.decode(),ident)
            item=catalog.items[ident]
            labels=[r.get("l") for r in doc["lines"]]
            if key(labels[0])!=key(item["name"]) or f'Item Level {item["scalingOptions"]["0"]["ilvl"]}' not in labels:
                raise ValueError(f"Unverified name or level for {ident}")
            obs=observations(doc,slug,drop)
            rows.append(dict(slug=slug,id=ident,name=item["name"],npcId=npc,boss=drop["boss"],
                             friendly=drop.get("friendly",[]),url=url,sha256=hashlib.sha256(raw).hexdigest(),
                             samples=obs))
    return dict(loot=hashlib.sha256(VERIFIED.read_bytes()).hexdigest(),
                rates=hashlib.sha256(RATES.read_bytes()).hexdigest(),rows=rows)


def item_counts(evidence):
    """Keep only observed NeverFF counts. Recorder observations are a separate population."""
    counts={}
    for row in evidence["rows"]:
        pair=row["samples"].get("neverff")
        if pair is None:
            continue
        seen,kills=pair
        if type(seen) is not int or type(kills) is not int or not 0<seen<=kills:
            raise ValueError("Invalid item counts")
        key=f'{row["npcId"]}/{row["id"]}'
        zone=counts.setdefault(row["slug"],{})
        if key in zone:
            raise ValueError("Duplicate item count")
        zone[key]=dict(seen=seen,kills=kills,href=row["url"])
    return counts


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","pages","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--counts",type=Path)
    args=parser.parse_args()
    evidence=review(args.database,args.pages)
    args.report.write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+"\n")
    if args.counts:
        args.counts.write_text(json.dumps(item_counts(evidence),indent=2)+"\n")
    print(len(evidence["rows"]),"routes",Counter(tuple(r["samples"]) for r in evidence["rows"]))
