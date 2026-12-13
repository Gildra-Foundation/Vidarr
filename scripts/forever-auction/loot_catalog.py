"""Reconcile the Forever instance tables against the pinned combat database."""
import argparse
import hashlib
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata

from variants import CATALOG_SHA256, MarketCatalog, raid_items

HERE = Path(__file__).resolve().parent
TABLE = HERE.parent.parent/"apps/web/components/wow/forever/instanceSupplement.json"
VERIFIED = HERE/"verified-loot.json"
ZONES = {
    "ragefire-chasm":2437, "the-deadmines":1581, "wailing-caverns":718,
    "shadowfang-keep":209, "blackfathom-deeps":719, "the-stockade":717,
    "gnomeregan":721, "razorfen-kraul":491, "scarlet-monastery":796,
    "uldaman":1337, "razorfen-downs":722, "zul-farrak":1176, "maraudon":2100,
    "sunken-temple":1477, "blackrock-depths":1584, "blackrock-spire":1583,
    "dire-maul":2557, "stratholme":2017, "scholomance":2057, "hall-of-thanes":16919,
    "ruins-of-lordaeron":16611, "excavation-site":16732, "city-of-dalaran":16544,
    "alcaz-prison":16620, "blackmaw-hold":16554, "the-drowned-city":16550,
    "kroldok-stronghold":16842, "shapers-terrace":16667,
}
TYPES = {1:1,2:2,3:3,16:4,5:5,20:5,9:6,10:7,6:8,7:9,8:10,11:11,12:12,
         13:13,14:13,17:13,21:13,22:13,23:13,15:14,25:14,26:14,28:14}


def key(name):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", (name or "").lower()))


def reconcile(row, zone, catalog, npcs, *, suffix=None):
    item = catalog.items.get(row["id"])
    if not item:
        return "outsideCatalog"
    if not key(row["boss"]):
        return "missingBoss"
    if key(row["name"]["en"]) != key(item["name"]):
        return "itemName"
    payload = {"id":row["id"]}
    if suffix is not None:
        payload["bonus_lists"] = [suffix]
    variant, reason = catalog.resolve(payload)
    if not variant:
        return reason
    if item["type"] != TYPES.get(row["slot"]):
        return "slot"
    if (row["itemLevel"], row["level"]) != (item["scalingOptions"]["0"]["ilvl"], item.get("reqLvl",0)):
        return "level"
    drops = [s["drop"] for s in item.get("sources",[]) if "drop" in s]
    if not drops:
        return "noDrop"
    ids = {d["npcId"] for d in drops if d.get("zoneId")==zone and
           (npc:=npcs.get(d.get("npcId"))) and npc.get("zoneId")==zone and
           key(npc["name"])==key(row["boss"])}
    if len(ids)!=1:
        return "bossOrZone"
    npc_id = ids.pop()
    return dict(id=variant.base, npcId=npc_id, boss=npcs[npc_id]["name"])


def verified_correction(row, slug, proof, catalog, npcs):
    # Event headings and NPC names differ. Recheck the item record against
    # the pinned simulator, never use a fuzzy name or global event alias.
    if (proof["slug"] != slug or proof["id"] != row["id"] or proof["previous"] != row["boss"]
            or not re.fullmatch(r"https://azeroth\.wiki/forever/items/[a-z0-9-]+", proof["url"])
            or not re.fullmatch("[0-9a-f]{64}", proof["sha256"])):
        raise ValueError("Wrong Forever evidence identity")
    match = reconcile(dict(row, boss=proof["boss"]), ZONES[slug], catalog, npcs)
    if not isinstance(match, dict) or match["npcId"] != proof["npcId"]:
        raise ValueError("Independent creature evidence does not agree with the catalog")
    match["evidence"] = proof["url"]
    if "friendly" in proof:
        if proof["friendly"] not in (["alliance"], ["horde"]):
            raise ValueError("Invalid friendly faction")
        match["friendly"] = proof["friendly"]
    return match


def include_drop(drops, match):
    if not isinstance(match, dict):
        return False
    for existing in drops:
        if (existing["id"], existing["npcId"]) == (match["id"], match["npcId"]):
            # A second citation is not another drop. Retain the per-item
            # citation and any restriction even if the generic row came first.
            if existing["boss"] != match["boss"] or (
                    "friendly" in existing and "friendly" in match and existing["friendly"] != match["friendly"]):
                raise ValueError("Conflicting creature evidence")
            existing.update(match)
            return False
    drops.append(match)
    return True


def raid_roster(slug, data):
    ids = data["identifiers"]
    names = data["encounters"]
    if (data["rosterSource"] != "https://foreverdb.net/raids/" + slug
            or set(ids) != set(names) or len({key(n) for n in names}) != len(names)):
        raise ValueError("Incomplete raid roster")
    seen = {"creatureId":set(), "encounterId":set()}
    for row in ids.values():
        if not row:
            raise ValueError("Missing raid identity")
        for field,value in row.items():
            if field not in seen or type(value) is not int or value <= 0 or value in seen[field]:
                raise ValueError("Invalid raid identity")
            seen[field].add(value)
    # An encounter may be a group. Never use a journal encounter ID as a drop NPC.
    return {key(name):row.get("creatureId") for name,row in ids.items()}


def raid_npcs(identities, zone, npcs):
    return [npc for npc in npcs.values() if zone and npc.get("zoneId")==zone
            and identities.get(key(npc["name"]))==npc["id"]]


def checked_name(row, slug, match, proof):
    if (not isinstance(match,dict) or any(match[k]!=proof[k] for k in ("id","npcId","boss"))
            or proof["slug"]!=slug or proof["name"]!=row["name"]["en"]
            or proof["previousName"]==proof["name"] or not re.fullmatch("[0-9a-f]{64}",proof["sha256"])
            or proof["url"]!="https://azeroth.wiki/forever/items/"+re.sub("[^a-z0-9]+","-",proof["name"].lower()).strip("-")):
        raise ValueError("Unverified renamed item")
    return dict(match,evidence=proof["url"])


def terrace_sources(result, report, npcs, proof):
    slug = "shapers-terrace"
    source = result["sources"][slug]
    audit = report["locations"][slug]
    page = "https://www.neverff.com/wow-forever/dungeons/" + slug
    # Rebuild the extracted proof with review_december_catalog.py before accepting a new snapshot.
    if hashlib.sha256(json.dumps(proof,sort_keys=True).encode()).hexdigest()!="1e48f58ae1bbb64f6f91b8af0a2eab76bde23a5292a6fd1707dc2c1a603f3360":
        raise ValueError("Unexpected Terrace evidence")
    # King Op is missing from the older combat database. Use the reviewed NPC only in this dungeon.
    new = proof["newNpc"]
    if new["id"] in npcs:
        raise ValueError("Review updated NPC catalog")
    npcs = npcs | {new["id"]:new}
    drops = source["drops"]
    items = {d["id"] for d in drops}
    for row in proof["additions"]:
        npc = npcs[row["npcId"]]
        percent,kills,anchor,*flags = row["sample"]
        if (row["id"] not in items or npc["name"]!=row["boss"] or npc["zoneId"]!=ZONES[slug]
                or any(d.get("friendly") and d["npcId"]==npc["id"] for d in drops)
                or not 0<percent<=100 or type(kills)!=int or kills<=0 or type(anchor)!=int or anchor<=0
                or flags not in ([],[1])):
            raise ValueError("Unverified Terrace source")
        match = dict(id=row["id"],npcId=npc["id"],boss=npc["name"],evidence=page+"#boss-"+str(anchor))
        if not include_drop(drops,match):
            raise ValueError("Duplicated Terrace source")
    count = len(proof["additions"])
    audit["terrace"] = dict(source=page,sha256=proof["sha256"],revision=proof["revision"],additional=count)
    audit["total"] += count
    audit["counts"]["verified"] += count


def audit(database,secondary=True,*,terrace=True):
    catalog = MarketCatalog.load(database)
    raw = json.loads(database.read_bytes())
    npcs = {n["id"]:n for n in raw["npcs"]}
    zones = {z["id"]:z["name"] for z in raw["zones"]}
    tables = json.loads(TABLE.read_bytes())
    if set(tables)!=set(ZONES):
        raise ValueError("Review changed dungeon list")
    evidence = json.loads((HERE/"dungeon-evidence.json").read_bytes())
    proofs = {(row["slug"], row["id"], row["previous"]): row for row in evidence}
    if len(proofs) != len(evidence):
        raise ValueError("Duplicate dungeon item proof")
    names=json.loads((HERE/"renamed-drops.json").read_bytes())
    renamed={r["id"]:r for r in names}
    if set(renamed)!={12709,22403} or len(names)!=len(renamed):
        raise ValueError("Review renamed Forever items")
    result = dict(edition="forever", catalog=CATALOG_SHA256, sources={})
    report = dict(catalog=CATALOG_SHA256, locations={}, excluded=[], reconciled=[])
    for slug, data in tables.items():
        zone = ZONES[slug]
        counts = Counter()
        drops = []
        for index,row in enumerate(data["loot"]):
            match = reconcile(row,zone,catalog,npcs)
            if row["id"] in renamed:
                match=checked_name(row,slug,match,renamed.pop(row["id"]))
            if match == "bossOrZone":
                proof = proofs.pop((slug, row["id"], row["boss"]), None)
                if proof:
                    match = verified_correction(row, slug, proof, catalog, npcs)
                    report["reconciled"].append(proof)
            if include_drop(drops, match):
                counts["verified"] += 1
            else:
                reason = "duplicate" if isinstance(match,dict) else match
                counts[reason] += 1
                report["excluded"].append(dict(slug=slug,row=index,id=row["id"],boss=row["boss"],reason=reason))
        report["locations"][slug] = dict(total=len(data["loot"]),counts=counts,source=data["source"])
        result["sources"][slug] = dict(zoneId=zone,name=zones[zone],kind="dungeon",source=data["source"],drops=drops)
    if proofs or renamed:
        raise ValueError("Unused dungeon evidence, review changed source rows")
    if secondary:
        from dungeon_crosscheck import apply, OUTPUT
        apply(result,report,catalog,npcs,json.loads(OUTPUT.read_bytes()))
        for proof in names:
            table=report["locations"][proof["slug"]]["secondary"]
            if table["source"]!=proof["playfulls"] or table["sha256"]!=proof["bossTableSHA256"]:
                raise ValueError("Renamed item boss table changed")
    if secondary and terrace:
        terrace_sources(result,report,npcs,json.loads((HERE/"terrace-sources.json").read_bytes()))
    raids = json.loads((HERE/"raid-evidence.json").read_bytes())
    if set(raids)!={"barrow-deeps","hyjal-summit","onyxias-lair"}:
        raise ValueError("Review changed raid list")
    raw_proof = (HERE/"raid-proof.json").read_bytes()
    if hashlib.sha256(raw_proof).hexdigest() != "f85687d6bffa53881c760d41909b7e13ee3c7285f5df15289b31410abf952c73":
        raise ValueError("Review updated raid tables")
    proof = json.loads(raw_proof)["raids"]
    remaining = {i["id"] for i in raid_items()}
    for slug, data in raids.items():
        raid_roster(slug, data)
        table = proof[slug]
        zone = table["zoneId"]
        if set(data["encounters"]) != set(table["bosses"]) or data["loot"]:
            raise ValueError("Raid roster changed")
        drops = []
        counts = Counter()
        for boss, group in table["bosses"].items():
            identity = data["identifiers"][boss]
            for row in group["rows"]:
                ident = row["id"]
                if reason := row.get("excluded"):
                    counts[reason] += 1
                    report["excluded"].append(dict(slug=slug, id=ident, boss=boss, reason=reason))
                    continue
                remaining.remove(ident)
                if not catalog.resolve({"id": ident})[0]:
                    raise ValueError("Invalid raid equipment")
                # A group encounter may have no single creature (Time-Lost Battalion).
                drop = dict(id=ident, boss=boss, npcId=identity.get("creatureId"),
                            evidence=group["urls"][row["refs"][0]])
                if "encounterId" in identity:
                    drop["encounterId"] = identity["encounterId"]
                drops.append(drop)
                counts["verified"] += 1
        source = next(iter(table["bosses"].values()))["urls"][0]
        report["locations"][slug] = dict(total=sum(counts.values()), counts=counts, source=source,
            matchingNpcs=raid_npcs(raid_roster(slug, data), zone, npcs), encounters=data["encounters"],
            rosterSource=data["rosterSource"], identifiers=data["identifiers"], status="verifiedDrops")
        result["sources"][slug] = dict(zoneId=zone, name=data["name"], kind="raid", source=source, drops=drops)
    if remaining:
        raise ValueError("Raid items without a verified route")
    return result,report


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--database",required=True,type=Path)
    parser.add_argument("--report",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    result,report = audit(args.database)
    if args.report:
        args.report.write_text(json.dumps(report,indent=2)+"\n")
    print(
        sum((Counter(s["counts"]) for s in report["locations"].values()),Counter()))
    if args.write:
        VERIFIED.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    elif result!=json.loads(VERIFIED.read_bytes()):
        raise SystemExit("Verified loot is stale")
