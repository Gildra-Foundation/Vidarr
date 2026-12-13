"""Reproduce the item and spell identity check against the Forever Wowhead API."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import html
import json
from pathlib import Path
import re
from urllib.request import urlopen

from review_raid_loot import HERE, REV

API = "https://nether.wowhead.com/forever/tooltip/"
COMPANION = 278476  # Bark of the Scale. Owned gear only, no verified raid source.
SET_SPELLS = {22648, 22649, 1314828, 1308237, 1298478, 18681, 1305732, 1307792}


def review(folder, database):
    def fetch(key):
        path = folder / key.replace("/", "-")
        if not path.exists():
            with urlopen(API+key, timeout=30) as reply:
                raw = reply.read()
            if not json.loads(raw).get("tooltip"):
                raise ValueError(key)
            path.write_bytes(raw)
        raw = path.read_bytes()
        return key, (json.loads(raw), hashlib.sha256(raw).hexdigest())

    proof = json.loads((HERE/"raid-proof.json").read_bytes())
    ids = {r["id"] for z in proof["raids"].values() for b in z["bosses"].values()
           for r in b["rows"] if r.get("supplement") == "effects"}
    raw = database.read_bytes()
    if len(ids) != 51 or hashlib.sha256(raw).hexdigest() != proof["hashes"][
            f"https://raw.githubusercontent.com/wowsims/forever/{REV}/assets/database/db.json"]:
        raise ValueError("Unexpected raid roster or database")
    db = {i["id"]:i for i in json.loads(raw)["items"]}
    spells = sorted(SET_SPELLS | {e["buffId"] for i in ids | {COMPANION} for e in db[i].get("itemEffects", [])})
    keys = [f"item/{i}" for i in sorted(ids | {COMPANION})] + [f"spell/{s}" for s in spells]
    with ThreadPoolExecutor(5) as pool:
        results = dict(pool.map(fetch, keys))
    records = []
    for i in sorted(ids | {COMPANION}):
        item = db[i]
        info, digest = results[f"item/{i}"]
        text = html.unescape(re.sub("<[^>]+>", "", info["tooltip"]))
        if (info["name"] != item["name"] or info["quality"] != item["quality"]
                or not re.search(r"Item Level "+str(item["scalingOptions"]["0"]["ilvl"])+r"(?!\d)", text)
                or item.get("icon",info["icon"]) != info["icon"]):
            raise ValueError(f"Wowhead item mismatch {i}")
        records.append(dict(id=i, icon=info["icon"], sha256=digest, ownedOnly=i==COMPANION))
    return dict(api=API, revision=REV, records=records,
                spells={str(s):results[f"spell/{s}"][1] for s in spells})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True)
    data = review(args.folder, args.database)
    out = HERE/"raid-wowhead.json"
    if args.write:
        out.write_text(json.dumps(data,indent=2)+"\n")
    elif data != json.loads(out.read_bytes()):
        raise SystemExit("Review changed Wowhead snapshot")
