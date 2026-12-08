"""Possible rolls on confirmed dungeon drops. No roll frequency is inferred."""
import argparse
import json
from pathlib import Path

from loot_catalog import CATALOG_SHA256, MarketCatalog, TABLE, ZONES, reconcile

OUTPUT = Path(__file__).with_name("suffix-drops.json")


def audit(database):
    catalog = MarketCatalog.load(database)
    npcs = {n["id"]:n for n in json.loads(database.read_bytes())["npcs"]}
    tables = json.loads(TABLE.read_bytes())
    sources, excluded = {}, []
    for slug, zone in ZONES.items():
        for index, row in enumerate(tables[slug]["loot"]):
            if reconcile(row, zone, catalog, npcs) != "unresolvedSuffix":
                continue
            item = catalog.items[row["id"]]
            options = sorted(item["randomSuffixOptions"])
            if not options or len(options)!=len(set(options)) or not item["scalingOptions"]["0"].get("randPropPoints"):
                raise ValueError(f"Unverified suffix options for {row['id']}")
            matches = [reconcile(row, zone, catalog, npcs, suffix=s) for s in options]
            match = matches[0]
            if any(m!=match for m in matches) or match=="unresolvedSuffix":
                raise ValueError(f"Ambiguous source for {row['id']}")
            if not isinstance(match,dict):
                excluded.append(dict(slug=slug,row=index,id=row["id"],reason=match))
                continue
            sources.setdefault(slug,[]).append(dict(**match,suffixes=options))
    return dict(edition="forever", catalog=CATALOG_SHA256, sources=sources, excluded=excluded)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--database",required=True,type=Path)
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    data=audit(args.database)
    if args.write:
        OUTPUT.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    elif data!=json.loads(OUTPUT.read_bytes()):
        raise ValueError("Random suffix evidence changed")
    print(sum(map(len,data["sources"].values())), "conditional sources,",len(data["excluded"]), "rejected")
