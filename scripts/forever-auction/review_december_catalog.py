"""Offline cross-check. Never publish candidates into the verified loot manifest."""
import argparse
import hashlib
import json
from pathlib import Path

from loot_catalog import VERIFIED, ZONES, audit, key, raid_npcs, raid_roster
from observed_rates import BASE, extract
from verify_december_effects import CANDIDATE, DATABASE, CATALOG_SHA256, WOWSIMS, read_candidate, require


def drops(items):
    for item in items:
        for source in item.get("sources", []):
            if "drop" in source:
                yield item["id"], source["drop"]


def raid_rows(data, roster):
    npcs = {n["id"]:n for n in data["npcs"]}
    sources = list(drops(data["items"]))
    for slug, raid in roster.items():
        ids = raid_roster(slug, raid)
        zones = [z["id"] for z in data["zones"] if key(z["name"]) == key(raid["name"])]
        require(len(zones) <= 1, "Ambiguous raid zone")
        zone = zones[0] if zones else None
        matched = {n["id"] for n in raid_npcs(ids, zone, npcs)}
        for name, identity in raid["identifiers"].items():
            npc = identity.get("creatureId")
            # Keep loose NPC hits visible for review, even if the zone is missing.
            hits = [(i, s.get("zoneId")) for i,s in sources if npc and s.get("npcId")==npc]
            yield dict(raid=slug, encounter=name, source=raid["rosterSource"], **identity,
                       zone=zone, matched=npc in matched, rawNpcHits=hits,
                       items=sorted({i for i,z in hits if npc in matched and z==zone}))


def review(database, candidate, page):
    raw = database.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==CATALOG_SHA256, "Unexpected release database")
    old, new = json.loads(raw), read_candidate(candidate)
    manifest, _ = audit(database,terrace=False)
    require(manifest["catalog"]==CATALOG_SHA256, "Mismatched loot")
    roster = json.loads(VERIFIED.with_name("raid-evidence.json").read_bytes())
    ids = {d["id"] for s in manifest["sources"].values() if s["kind"]=="dungeon" for d in s["drops"]}
    before, after = [{r["id"]:r for r in data["items"]} for data in (old,new)]
    changes = []
    for i in sorted(ids):
        x,y = before[i],after[i]
        if x!=y:
            fields = sorted(f for f in x.keys()|y.keys() if x.get(f)!=y.get(f))
            changes.append(dict(id=i, name=x["name"], fields=fields))
    slug = "shapers-terrace"
    zone = ZONES[slug]
    names = {n["id"]:n["name"] for n in new["npcs"] if n.get("zoneId")==zone}
    live = {(d["id"],d["npcId"]) for d in manifest["sources"][slug]["drops"]}
    def pairs(data):
        return {(i,s["npcId"]) for i,s in drops(data["items"]) if i in ids and s.get("zoneId")==zone and s.get("npcId")}
    left,right = pairs(old),pairs(new)
    changed = {i for i,n in left^right}
    options = [dict(id=i,npcId=n,boss=names[n]) for i,n in sorted(left|right|live) if i in changed]
    content = page.read_bytes()
    samples = extract(slug,content.decode(),options)["samples"]
    for row in options:
        pair = row["id"],row["npcId"]
        row.update(release=pair in left,candidate=pair in right,verified=pair in live,
                   sample=samples.get(f"{pair[1]}/{pair[0]}"))
    proof = json.loads(VERIFIED.with_name("terrace-sources.json").read_bytes())
    additions = [{k:row[k] for k in ("id","npcId","boss","sample")} for row in options
                 if row["candidate"] and not row["verified"] and row["sample"]]
    require(proof==dict(revision=CANDIDATE,catalog=DATABASE,page=BASE+slug,
                        sha256=hashlib.sha256(content).hexdigest(),additions=additions,
                        newNpc=next(n for n in new["npcs"] if n["id"]==261993)),
            "Review changed Terrace evidence")
    return dict(release=WOWSIMS,candidate=CANDIDATE,catalogs=[CATALOG_SHA256,DATABASE],
                dungeonItems=len(ids),changes=changes,releaseRaids=list(raid_rows(old,roster)),
                candidateRaids=list(raid_rows(new,roster)),source=BASE+slug,
                sha256=hashlib.sha256(content).hexdigest(),sources=options)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","candidate","page","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    args.report.write_text(json.dumps(review(args.database,args.candidate,args.page),indent=2)+"\n")
