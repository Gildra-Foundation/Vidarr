"""Cross-check public Playfulls boss tables against the Forever client and combat catalog."""
import argparse
from collections import Counter
import gzip
import hashlib
import html
import json
from pathlib import Path
import re

from loot_catalog import HERE, TABLE, ZONES, key, reconcile
from variants import CATALOG_SHA256, MarketCatalog

SLUGS = {"the-deadmines":"deadmines","the-drowned-city":"drowned-city",
         "excavation-site":"excavation-site-wetlands","the-stockade":"stormwind-stockade",
         "zul-farrak":"zulfarrak"}
BASE = "https://playfulls.com/loot-tables/dungeons/"
OUTPUT = HERE/"dungeon-crosscheck.json"


def records():
    root = TABLE.parents[3]/"data/wow/forever/database/item"
    result = {}
    for file in sorted(root.glob("[0-9]*.json.gz")):
        with gzip.open(file) as stream:
            result.update({int(k):v for k,v in json.load(stream).items()})
    if not result:
        raise ValueError("Missing Forever client data")
    return result


def page_rows(directory,slug):
    name = SLUGS.get(slug,slug)
    page = (directory/(name+".html")).read_text()
    if re.findall(r'<link rel="canonical" href="([^"]+)"',page)!=[BASE+name]:
        raise ValueError("Unexpected dungeon page")
    data, = re.findall(r'<script type="application/json" id="lt-data">(.*?)</script>',page,re.S)
    meta = json.loads(data)
    if meta["slug"]!=name:
        raise ValueError("Wrong dungeon data")
    extra = {}
    more = meta.get("more")
    if more:
        if not re.fullmatch(r"/loot/"+re.escape(name)+r"\.[0-9a-f]+\.json",more):
            raise ValueError("Unrecognised loot continuation")
        extra = json.loads((directory/Path(more).name).read_bytes())
    rows = []
    sections = re.findall(r'<section class="ltbg"[^>]*?data-boss="([^"]*)"([^>]*)>(.*?)</section>',page,re.S)
    if not sections or len(sections)!=page.count('<section class="ltbg"'):
        raise ValueError("Incomplete boss list")
    for boss,tag,content in sections:
        boss = html.unescape(boss)
        if "data-lazy" in tag:
            content = extra.pop(boss)
        links = re.findall(r'href="/item/(\d+)[^"]*"[^>]*>([^<]*)</a>',content)
        if len(links)!=content.count('href="/item/'):
            raise ValueError("Incomplete item list")
        rows.extend((boss,int(i),html.unescape(label)) for i,label in links)
    if extra or not rows:
        raise ValueError("Unmatched boss data")
    return sorted(rows)


def identify(slug,boss,ident,label,library,catalog,npcs):
    item = catalog.items.get(ident)
    if not item:
        return "outsideCatalog"
    if not item.get("type"):
        return "nonEquipment"
    if not catalog.resolve({"id":ident})[0]:
        return "variant"
    if key(label)!=key(item["name"]):
        return "itemName"
    record = library.get(ident)
    if not record or record["id"]!=ident or record.get("edition")!="forever" or not record.get("icon"):
        return "missingClientRecord"
    row = dict(id=ident,boss=boss,name=record["name"],slot=record.get("slotId"),level=record.get("requiredLevel",0),
               itemLevel=record.get("level"))
    return reconcile(row,ZONES[slug],catalog,npcs)


def generate(directory,database,base):
    catalog = MarketCatalog.load(database)
    npcs = {n["id"]:n for n in json.loads(database.read_bytes())["npcs"]}
    library = records()
    tables = json.loads(TABLE.read_bytes())
    result = {}
    for slug in ZONES:
        rows = page_rows(directory,slug)
        accepted = {(key(x["boss"]),x["id"]) for x in base["sources"][slug]["drops"]}
        listed = {(key(x["boss"]),x["id"]) for x in tables[slug]["loot"]}
        counts = Counter()
        new = []
        rejected = []
        for boss,ident,label in rows:
            pair = key(boss),ident
            if pair in accepted:
                counts["existing"]+=1
                continue
            if pair in listed:
                counts["alreadyReviewed"]+=1
                continue
            candidate = identify(slug,boss,ident,label,library,catalog,npcs)
            if isinstance(candidate,str):
                counts[candidate]+=1
                rejected.append([ident,boss,candidate])
                continue
            counts["additional"]+=1
            new.append([ident,candidate["npcId"]])
            accepted.add(pair)
        result[slug] = dict(source=BASE+SLUGS.get(slug,slug),total=len(rows),counts=dict(counts),
                            sha256=hashlib.sha256(json.dumps(rows,separators=(",",":")).encode()).hexdigest(),
                            additions=sorted(new),rejected=rejected)
    return dict(catalog=CATALOG_SHA256,locations=result)


def apply(result,report,catalog,npcs,proof):
    if proof["catalog"]!=CATALOG_SHA256 or set(proof["locations"])!=set(ZONES):
        raise ValueError("Incomplete dungeon cross-check")
    library = records()
    for slug,data in proof["locations"].items():
        if (data["source"]!=BASE+SLUGS.get(slug,slug) or not re.fullmatch("[a-f0-9]{64}",data["sha256"])
                or data["total"]!=sum(data["counts"].values())
                or len(data["additions"])!=data["counts"].get("additional",0)):
            raise ValueError("Invalid secondary evidence")
        source = result["sources"][slug]
        seen = {(d["id"],d["npcId"]) for d in source["drops"]}
        for ident,npc in data["additions"]:
            match = identify(slug,npcs[npc]["name"],ident,library[ident]["name"]["en"],library,catalog,npcs)
            if (not isinstance(match,dict) or match["npcId"]!=npc or (ident,npc) in seen or
                    any(d.get("friendly") and d["npcId"]==npc for d in source["drops"])):
                raise ValueError("Invalid or restricted secondary drop")
            source["drops"].append(dict(match,evidence=data["source"]))
            seen.add((ident,npc))
        audit = report["locations"][slug]
        audit["secondary"] = dict(source=data["source"],counts=data["counts"],sha256=data["sha256"])
        audit["total"]+=len(data["additions"])
        audit["counts"]["verified"]+=len(data["additions"])


if __name__=="__main__":
    from loot_catalog import audit
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database",required=True,type=Path)
    parser.add_argument("--pages",required=True,type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    base,_ = audit(args.database,secondary=False)
    proof = generate(args.pages,args.database,base)
    if args.write:
        OUTPUT.write_text(json.dumps(proof,ensure_ascii=False,indent=2)+"\n")
    elif proof!=json.loads(OUTPUT.read_bytes()):
        raise SystemExit("Secondary tables have changed")
    print(sum(x["total"] for x in proof["locations"].values()),"rows",
          sum(len(x["additions"]) for x in proof["locations"].values()),"new routes")
