"""Reconcile per-creature Forever evidence from offline public item pages, without executing page code."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from loot_catalog import TABLE, ZONES, reconcile, key
from variants import MarketCatalog

EVIDENCE = Path(__file__).with_name("dungeon-evidence.json")
SITE = "https://azeroth.wiki"


def item_document(page, item_id):
    canonical, = re.findall(r'<link rel="canonical" href="(https://azeroth\.wiki/forever/items/[a-z0-9-]+)"', page)
    parts = re.findall(r'<script[^>]*>self\.__next_f\.push\((.*?)\)</script>', page)
    stream = "".join(obj[1] for part in parts if (obj := json.loads(part))[0] == 1)
    if f'"subject":"/forever/items/{item_id}","returnTo":"{canonical[len(SITE):]}"' not in stream:
        raise ValueError(f"Item identity mismatch for {item_id}")
    start = stream.rfind('"item":{', 0, stream.index('"places":'))
    if start < 0:
        raise ValueError("Missing item document")
    data, _ = json.JSONDecoder().raw_decode(stream[start+7:])
    marker = f'"items":{{"{item_id}":'
    start = stream.find(marker)
    if start >= 0:
        item, _ = json.JSONDecoder().raw_decode(stream[start+len(marker):])
        if item["id"] == item_id and canonical == f'{SITE}/forever/items/{item["slug"]}':
            data["record"] = item
    return canonical, data


def creatures(doc, zone_path):
    for drop in doc["drops"]:
        if (drop.get("kind") == "Creature" and drop.get("method") == "corpse" and
                (drop.get("group") or {}).get("href") == zone_path):
            npc = drop["id"]
            samples = doc["samples"].get(f"npc:{npc}", {}).get("samples", [])
            yield npc, drop, samples
    for extra in doc["more"]:
        if extra.get("type") == "Drop" and (extra.get("group") or {}).get("href") == zone_path:
            yield extra["npc"], extra, extra.get("samples", [])
    if isinstance(doc["zones"], list):
        for section in doc["zones"]:
            if (section.get("group") or {}).get("href") == zone_path:
                for row in section["rows"]:
                    if row["type"] == "Drop" and re.fullmatch(r"npc:[1-9]\d*", row["key"]):
                        yield int(row["key"][4:]), row, row.get("samples", [])


def extract(raw, slug, row, catalog, npcs):
    url, doc = item_document(raw.decode(), row["id"])
    lines = [line.get("l") for line in doc["lines"]]
    if (key(lines[0]) != key(row["name"]["en"]) or f'Item Level {row["itemLevel"]}' not in lines or
            (row["level"] and f'Requires Level {row["level"]}' not in lines)):
        return None
    path = "/forever/dungeons/" + ("excavation-site-wetlands" if slug == "excavation-site" else slug)
    matches = []
    for npc, drop, samples in creatures(doc, path):
        match = reconcile(dict(row, boss=drop["name"]), ZONES[slug], catalog, npcs)
        if not isinstance(match, dict) or match["npcId"] != npc:
            continue
        proof = dict(slug=slug, previous=row["boss"], **match, url=url, sha256=hashlib.sha256(raw).hexdigest())
        if drop.get("friendly"):
            if not set(drop["friendly"]) <= {"alliance", "horde"}:
                raise ValueError("Unknown faction restriction")
            proof["friendly"] = sorted(drop["friendly"])
        if isinstance(samples, list):
            counts = {s["by"]: [s["seen"], s["trials"]] for s in samples
                      if s.get("by") in ("recorder", "neverff") and
                      type(s.get("trials")) is int and type(s.get("seen")) is int and
                      0 <= s["seen"] <= s["trials"] and s["trials"] > 0}
            if counts:
                proof["observations"] = counts
        matches.append(proof)
    # Some cards have only the item record and the encounter link, without sample counts.
    record = doc.get("record", {})
    if not matches and not doc["drops"] and not doc["more"] and not isinstance(doc["zones"], list):
        for src in record.get("sources", []):
            if not src.get("boss") or not src.get("dungeon"):
                continue
            link = doc["places"].get(f'dungeon:{src["dungeon"]}/{src["boss"]}', "")
            if (not link.startswith(path+"/") or not link.endswith("#tab=loot") or
                    record["level"] != row["level"] or record["itemLevel"] != row["itemLevel"]):
                continue
            match = reconcile(dict(row, boss=src["name"]), ZONES[slug], catalog, npcs)
            if isinstance(match, dict):
                matches.append(dict(slug=slug, previous=row["boss"], **match, url=url,
                                    sha256=hashlib.sha256(raw).hexdigest(), encounter=SITE+link))
    if len({proof["npcId"] for proof in matches}) != 1:
        return None
    # The same NPC may appear in both the recorder table and a second sample list.
    merged = matches[0]
    for proof in matches[1:]:
        if "friendly" in proof:
            merged["friendly"] = sorted(set(merged.get("friendly", [])) | set(proof["friendly"]))
        for provider, counts in proof.get("observations", {}).items():
            if merged.setdefault("observations", {}).setdefault(provider, counts) != counts:
                raise ValueError("Inconsistent counts for the same provider")
    return merged


def build(database, pages):
    catalog = MarketCatalog.load(database)
    npcs = {n["id"]: n for n in json.loads(database.read_bytes())["npcs"]}
    result = []
    for slug, data in json.loads(TABLE.read_bytes()).items():
        for row in data["loot"]:
            page = pages / (str(row["id"]) + ".html")
            if page.exists() and reconcile(row, ZONES[slug], catalog, npcs) == "bossOrZone":
                proof = extract(page.read_bytes(), slug, row, catalog, npcs)
                if proof:
                    result.append(proof)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--pages", type=Path, required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    proofs = build(args.database, args.pages)
    print("Confirmed individual creature drops:", len(proofs))
    if args.write:
        if not proofs:
            raise SystemExit("No usable pages")
        EVIDENCE.write_text(json.dumps(proofs, ensure_ascii=False, indent=2) + "\n")
    elif proofs != json.loads(EVIDENCE.read_bytes()):
        raise SystemExit("Item pages differ from the pinned evidence")
