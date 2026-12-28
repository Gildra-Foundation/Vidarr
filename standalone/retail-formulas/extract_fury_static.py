"""Rebuild the two-slot EU and US benchmarks from the pinned M87 static intake.

Pass the path to work/m87/allocations. raw.jsonl contains already admitted
auction variants (including the original intake price ceiling), not all items.
allocations.txt is the output of the Rust market_allocations --gear resolver
on the four static DBC tables for player level 81. No fallback or combat data.
Use the committed realm file to check every offer against its original buyout.
"""

import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DOCS = REPO / "docs/gildra-engine"
FIXTURE = DOCS / "fury-rotation/hybrid/static-screen/market.tsv"
SNAPSHOT = "eu-20261225-0622"
REALM = 1403
US = 3676
REALMS = {
    REALM: (
        SNAPSHOT,
        "f3ea14788bcc7d27b522a98043199a2593cbb4ddedcd80ac0736d0f7da945f44",
    ),
    US: (
        "us-20261225-0018",
        "c055bf0573bbf095ee40b5e956dc81ab2c84f982867babc327eda1844ce53274",
    ),
}
SLOTS = {"head": 1, "chest": 5}
HEADER = "slot lot item price_copper quantity strength armor crit haste mastery versatility".split()
STATS = (0, 36, 27, 28, 29, 30)
RAW = "449777a446401fd68af4f5cacd17c74deb482c0c5827052fa4be3b73f431ed3e"
ALLOCATIONS = "d1cf3b6748bb66e56d8d4926852f355bd75266a8c21191b4a13acd5ed78968fe"
DISPUTES = "15f6dd67ffa57aa99fa265b67edbc6738c708b4df3d936ddff59f55c25b8d7e7"


def checked(path, expected, unpack=False):
    data = path.read_bytes()
    if unpack:
        data = gzip.decompress(data)
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"unverified source {path}")
    return data


def equipped(slot):
    # Reuse the per-slot static inputs bound to the exact original profile.
    src = (HERE / "examples/support/elkardia.rs").read_text()
    [(line, item, stats)] = re.findall(
        rf'\("({slot}=[^"]*?,id=(\d+)[^"]*)",\s*\[([\d, ]+)\]\)', src
    )
    values = tuple(map(int, stats.split(",")))
    if (
        line not in (HERE.parent / "fury-poc/hero.simc").read_text().splitlines()
        or len(values) != 6
    ):
        raise ValueError(f"stale equipped {slot}")
    return (slot, 0, int(item), 0, 1, *values)


def auctions(realm=REALM):
    snapshot, digest = REALMS[realm]
    path = (
        REPO
        / "apps/web/tests/auction/completion/fixtures"
        / snapshot
        / f"{realm}.json.gz"
    )
    data = json.loads(checked(path, digest, unpack=True))
    return {row["id"]: row for row in data["auctions"]}


def verify_offer(offer, auction):
    slot = offer["change"]["slot"]
    item = auction["item"]
    expected = dict(
        slot=slot,
        itemId=item["id"],
        bonusIds=item.get("bonus_lists", []),
        contextId=item.get("context", 0),
        modifiers=item.get("modifiers", []),
    )
    if (
        offer["slots"] != [slot.upper()]
        or offer["change"] != expected
        or offer["lot"] != [auction["id"], auction["buyout"], auction["quantity"]]
        or auction["quantity"] != 1
        or min(auction["id"], auction["buyout"]) <= 0
    ):
        raise ValueError(f"mismatched lot {auction['id']}")


def classify(slot, fields):
    # The 46-element stat vector is the native appliedStatsV1 layout.
    if fields[3] == "fallback":
        return "fallback", None
    if fields[3] != "stats" or len(fields) < 66 or fields[57] != "gear":
        raise ValueError("invalid plate allocation")
    level, required, _, cls, sub, inv, socket = map(int, fields[4:11])
    if (cls, sub, inv) != (4, 4, SLOTS[slot]) or not 1 <= level <= 1000:
        return "incompatible", None
    if not 0 <= required <= 81:
        return "level", None
    if len(fields) != 66:
        return "effects", None
    # unique-equipped, set, profession, rank, three masks and socket count
    if socket or any(map(int, fields[58:66])):
        return "constraints", None
    stats = list(map(int, fields[11:57]))
    if any(v < 0 or (v and i not in (*STATS, 2)) for i, v in enumerate(stats)):
        return "other_stats", None
    return "accepted", tuple(stats[i] for i in STATS)


def key(offer):
    # Physical variant order, including all modifiers, from fury81_probe.changes.
    return json.dumps(offer["change"], separators=(",", ":"))


def extract(folder, realm=REALM):
    snapshot, _ = REALMS[realm]
    markets = list(map(json.loads, checked(folder / "raw.jsonl", RAW).splitlines()))
    [market] = [m for m in markets if (m["snapshot"], m["realm"]) == (snapshot, realm)]
    variants = dict.fromkeys(key(r) for m in markets for r in m["admitted"])
    rows = checked(folder / "allocations.txt", ALLOCATIONS).decode().splitlines()
    indexed = {}
    for i, (variant, line) in enumerate(zip(variants, rows, strict=True)):
        fields = line.split()
        if fields[:3] != ["72", "thane", str(i)]:
            raise ValueError("incorrect variant order")
        indexed[variant] = fields
    raw = checked(DOCS / "fury81-allocations-disputed.csv.gz", DISPUTES)
    disputed = {
        int(r["auction"])
        for r in csv.DictReader(gzip.decompress(raw).decode().splitlines())
        if (r["snapshot"], int(r["realm"])) == (snapshot, realm)
    }
    original = auctions(realm)
    counts = {slot: Counter() for slot in SLOTS}
    offers = {slot: [equipped(slot)] for slot in SLOTS}
    seen = set()
    for offer in market["admitted"]:
        slot = offer["change"]["slot"]
        if slot not in SLOTS:
            continue
        lot, price, quantity = offer["lot"]
        if lot in seen:
            raise ValueError(f"duplicate lot {lot}")
        seen.add(lot)
        verify_offer(offer, original[lot])
        if lot in disputed:
            counts[slot]["disputed"] += 1
            continue
        reason, stats = classify(slot, indexed[key(offer)])
        counts[slot][reason] += 1
        if stats is not None:
            offers[slot].append(
                (slot, lot, offer["change"]["itemId"], price, quantity, *stats)
            )
    return [r for slot in SLOTS for r in sorted(offers[slot])], counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--realm", type=int, choices=REALMS, default=REALM)
    args = parser.parse_args()
    rows, counts = extract(args.folder, args.realm)
    with args.output.open("x", newline="") as out:
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows(rows)
    print(json.dumps(counts, sort_keys=True))
