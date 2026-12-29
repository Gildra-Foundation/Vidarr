"""Audit frozen CLI outputs against pinned raw lots without running Rust or scoring gear."""

from collections import Counter
from bisect import bisect_left
import csv
import gzip
from hashlib import sha256
from itertools import product
import json
from math import isfinite
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
ENGINE = REPO / "standalone/retail-market"
CAPTURES = ENGINE / "captures.json"
RAW = REPO / "apps/web/tests/auction/completion/fixtures"
OLD = {
    ("eu-20261225-0622", 1403): "market.tsv",
    ("us-20261225-0018", 3676): "us-3676/market.tsv",
}
SLOTS = "head neck shoulders chest waist legs feet wrists hands finger1 finger2 trinket1 trinket2 back main_hand off_hand".split()
BASE = {"head": (22, 50, 21, 23, 0, 0), "chest": (22, 66, 23, 21, 0, 0)}
BUDGET = 12_500_000
BREAKS = (1_000_000, 5_000_000, 10_000_000, BUDGET)
FAILED = set(
    """invalid_item invalid_modifier unknown_modifier duplicate_modifier unknown_item
unknown_bonus unknown_tuning unknown_curve missing_config out_of_range unsupported catalog_mismatch
required_level level_unknown level_disagreement stat_conversion effect_or_constraint other_stats weapon_mismatch""".split()
)


def require(ok, context):
    if not ok:
        raise ValueError(context)


def pinned(path, digest):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, path)
    return json.loads(gzip.decompress(data) if path.suffix == ".gz" else data)


# InventoryType 5 and 20 share the chest slot. Both ring and both
# trinket slots share their respective inventory types.
ARMOR_INVENTORY = (1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 11, 12, 12, 16)


def opportunity(kind):
    family, sub, inv = kind
    if family == 4:
        if inv == 20:
            inv = 5
        if inv in {1, 3, 5, 6, 7, 8, 9, 10} and sub != 4:
            return 0
        return sum(1 << i for i, v in enumerate(ARMOR_INVENTORY) if inv == v)
    if family == 2 and sub in {0, 1, 4, 5, 6, 7, 8, 10, 13, 15}:
        if inv in {15, 17} and sub not in {1, 5, 6, 8, 10}:
            return 0
        return {13: 3, 15: 1, 17: 3, 21: 1, 22: 2, 26: 1}.get(inv, 0) << 14
    return 0


def decide(kinds, req):
    if not kinds:
        return "catalog_missing"
    if not kinds[0] or kinds[0] != kinds[1]:
        return "catalog_incomplete"
    if kinds[0][0] not in {2, 4}:
        return "not_equipment"
    if not req or not req[0] or req[0] != req[1]:
        return "catalog_incomplete"
    mask = opportunity(kinds[0])
    if not mask:
        return "wrong_slot"
    row = list(map(int, req[0]))
    if row[13] != kinds[0][2]:
        return "inventory_conflict"
    if row[0] and not row[0] & 1:
        return "class"
    if (row[1] or row[2]) and not row[1] & 512:
        return "race"
    if any(row[k] for k in (3, 5, 6, 7)):
        return "unverified_requirement"
    if row[9] & 2:
        return "faction"
    return mask


def intake(lot, budget, catalog):
    if lot["item"].get("pet_species_id") is not None:
        return "pet"
    if "buyout" not in lot:
        return "bid_only"
    if lot["buyout"] > budget:
        return "over_budget"
    return catalog.get(lot["item"]["id"], "catalog_missing")


def key(item):
    return (
        item["id"],
        item.get("context", 0),
        tuple(item.get("bonus_lists", [])),
        tuple((m["type"], m["value"]) for m in item.get("modifiers", [])),
    )


def verify_row(raw, trace, expected, levels):
    lot, item, price, qty, mask, why, plain = trace
    link = (raw["id"], "link")
    require(
        (lot, item, price, qty)
        == (raw["id"], raw["item"]["id"], raw.get("buyout"), raw["quantity"]),
        link,
    )
    require(all(type(x) is int and x > 0 for x in (lot, item, qty)), link)
    require(
        (price is None or type(price) is int and price > 0) and type(mask) is int, link
    )
    if isinstance(expected, str):
        require((mask, why, plain) == (0, expected, None), (lot, why, expected))
        return
    require(mask == expected, (lot, "mask", mask, expected))
    if plain is None:
        require(why in FAILED, (lot, "reason", why))
        return
    status = {1: "head", 8: "chest"}.get(mask, "ordinary_outside_pair")
    if qty != 1 and mask in (1, 8):
        status = "unverified_quantity"
    require(why == status, (lot, "status", why, status))
    stats, weapon, level = plain["stats"], plain["weapon"], plain["level"]
    require(
        type(level) is int
        and 1 <= level <= 1000
        and level == levels.get(key(raw["item"])),
        (lot, "level", level),
    )
    require(
        len(stats) == 6 and all(type(i) is int and 0 <= i < 2**32 for i in stats),
        (lot, "stats"),
    )
    require((weapon is not None) == bool(mask & 0xC000), (lot, "weapon"))
    if weapon is not None:
        lo, hi, speed, dps = weapon
        require(
            0 <= lo <= hi and 0 < speed and 0 < dps and all(map(isfinite, weapon)),
            (lot, "weapon", weapon),
        )


def pairs(offers, budget, frozen):
    menus = [
        [(0, 0, row)]
        + [
            (lot, price, stats)
            for lot, (slot, _, price, _, stats) in offers.items()
            if slot == part
        ]
        for part, row in BASE.items()
    ]
    best = {}
    count = 0
    for (a, x, head), (b, y, chest) in product(*menus):
        if x + y > budget:
            continue
        count += 1
        stats = tuple(u + v for u, v in zip(head, chest))
        cart = (x + y, a, b)
        best[stats] = min(cart, best.get(stats, cart))
    carts = sorted(best.values())
    require(
        (frozen["feasible"], frozen["unique"]) == (count, len(carts)),
        ("pairs", count, len(carts)),
    )
    predictions = frozen["predictions"]
    require(len(predictions) == min(5, len(carts) - 1), "missing prediction")
    ids = set()
    last = None
    for p in predictions:
        i = p["index"]
        require(type(i) is int and 0 < i < len(carts) and i not in ids, ("index", p))
        require((p["price"], *p["lots"]) == carts[i], ("cart", p, carts[i]))
        require(
            type(p["price"]) is int and all(type(v) is int for v in p["lots"]),
            ("price", p),
        )
        order = (-p["priority"], i)
        require(isfinite(order[0]) and (last is None or order > last), ("order", p))
        ids.add(i)
        last = order
    return count, len(carts), len(ids)


def legacy(name, realm, offers, raw):
    source = HERE.parent / "static-screen" / OLD[name, realm]
    before = {}
    equipped = set()
    with source.open() as f:
        for slot, *nums in list(csv.reader(f, delimiter="\t"))[1:]:
            lot, item, price, qty, *stats = map(int, nums)
            if not lot:
                require(
                    slot not in equipped
                    and item == {"head": 154029, "chest": 154026}[slot]
                    and tuple(stats) == BASE[slot]
                    and price == 0
                    and qty == 1,
                    "equipped",
                )
                equipped.add(slot)
                continue
            require(
                lot not in before and (item, price, qty) == raw[lot], ("old lot", lot)
            )
            before[lot] = slot, item, price, qty, tuple(stats)
    require(equipped == BASE.keys(), "equipped slots")
    require(
        before.keys() == offers.keys(), ("legacy stock", before.keys() ^ offers.keys())
    )
    for lot, value in before.items():
        require(value == offers[lot], ("legacy stats", lot, value, offers[lot]))
    totals = Counter(data[0] for data in offers.values())
    return [
        name,
        realm,
        len(before),
        len(offers),
        totals["head"],
        totals["chest"],
        sha256(source.read_bytes()).hexdigest(),
    ]


def captures():
    for name, pins in json.loads(CAPTURES.read_bytes()).items():
        root = RAW / name
        manifest = pinned(root / "manifest.json", pins[0])
        files = [f for f in manifest["files"] if f["id"] is not None]
        yield name, manifest["region"], files, pins


def audit(folder, name, region, source, catalog, limited, levels):
    realm = source["id"]
    info = json.loads((folder / "audit.json").read_bytes())
    frozen = json.loads((folder / "frozen.json").read_bytes())
    require(
        all(
            frozen[k] == v
            for k, v in dict(
                seed=56113,
                groups=4096,
                duration_us=120000000,
                batch_size=32,
                width_se=2,
            ).items()
        ),
        "unexpected forecast settings",
    )
    data = gzip.decompress((RAW / name / f"{realm}.json.gz").read_bytes())
    require(sha256(data).hexdigest() == source["sha256"], (name, realm, "raw digest"))
    rows = json.loads(data)["auctions"]
    del data
    expected = dict(
        snapshot=name,
        region=region,
        realm=realm,
        budget=BUDGET,
        slot_names=SLOTS,
        digest=source["sha256"],
        rows=source["rows"],
        complete_market=False,
        profile_sha256=sha256(
            (ENGINE.parent / "fury-poc/hero.simc").read_bytes()
        ).hexdigest(),
    )
    require(
        len(rows) == expected["rows"]
        and all(info[k] == v for k, v in expected.items()),
        (name, realm, "receipt"),
    )
    offers, raw, variants = {}, {}, {}
    slots = [Counter() for _ in SLOTS]
    reasons = Counter()
    amounts = Counter()
    with (folder / "lots.jsonl").open() as stream:
        for record, line in zip(rows, stream, strict=True):
            lot, item, price, qty, mask, why, plain = trace = json.loads(line)
            verify_row(record, trace, intake(record, BUDGET, catalog), levels)
            require(lot not in raw, (name, realm, "duplicate", lot))
            raw[lot] = item, price, qty
            reasons[why] += 1
            amounts["quantity"] += qty
            amounts["affordable"] += int(price is not None and price <= BUDGET)
            amounts["bid_only"] += int(price is None)
            if not mask:
                continue
            amounts["eligible"] += 1
            variant = key(record["item"])
            # Price, stock and lot ID are separate from physical variant identity.
            result = plain if plain is not None else why
            require(variants.setdefault(variant, result) == result, (lot, "variant"))
            if plain:
                require(item not in limited, (lot, "constraint"))
                amounts["ordinary"] += 1
                amounts["weapon"] += int(bool(plain["weapon"]))
            if why in BASE:
                offers[lot] = why, item, price, qty, tuple(plain["stats"])
            for i, slot in enumerate(slots):
                if mask & (1 << i):
                    slot["eligible"] += 1
                    slot["quantity"] += qty
                    slot["ordinary"] += int(bool(plain))
                    slot[bisect_left(BREAKS, price)] += 1
    counts = dict(reasons=dict(reasons), distinct_inputs=len(variants))
    for k in ("eligible", "ordinary"):
        counts[k] = [slot[k] for slot in slots]
    require(
        all(info["audit"][k] == v for k, v in counts.items()),
        (name, realm, "aggregate", counts),
    )
    summary = [
        name,
        realm,
        len(raw),
        *(
            amounts[k]
            for k in "quantity bid_only affordable eligible ordinary weapon".split()
        ),
        len(variants),
        reasons["head"],
        reasons["chest"],
        *pairs(offers, BUDGET, frozen),
    ]
    return summary, slots, reasons, offers, raw


def record_slots(rows, name, realm, slots):
    for slot, s in zip(SLOTS, slots, strict=True):
        bins = [s[i] for i in range(len(BREAKS))]
        require(sum(bins) == s["eligible"], (name, realm, slot))
        rows.append(
            [name, realm, slot, s["eligible"], s["quantity"], s["ordinary"], *bins]
        )


def check(run, out):
    complete = json.loads((run / "complete.json").read_bytes())
    jobs = [(name, s["id"]) for name, _, files, _ in captures() for s in files]
    require(
        complete["complete_market"] is False
        and complete["scope"] == "elkardia_plain_head_chest",
        "invalid scope",
    )
    require(
        len(set(jobs)) == len(jobs) == len(complete["jobs"]) == 14
        and all(j["stage"] == "frozen" for j in complete["jobs"]),
        "incomplete batch",
    )
    require(
        {d.name for d in run.iterdir() if d.is_dir()}
        == set(map(str, range(len(jobs)))),
        "batch folders",
    )
    raw = gzip.decompress((ENGINE / "data/levels.json.gz").read_bytes())
    require(
        sha256(raw).hexdigest()
        == "439f2d4ea90be88e4a512c8e381ee124c3cc180dba57e2d247c9bf92e559f687",
        "level source",
    )
    pin, entries = json.loads(raw)
    require(pin == sha256(CAPTURES.read_bytes()).hexdigest(), "level captures")
    levels = {(i, c, tuple(b), tuple(map(tuple, m))): l for i, c, b, m, l in entries}
    require(len(levels) == len(entries), "duplicate level")
    tables = {
        "counts": [
            "snapshot realm rows quantity bid_only affordable eligible ordinary weapons variants head chest feasible unique predicted".split()
        ],
        "slots": [
            "snapshot realm slot eligible quantity ordinary le_100g to_500g to_1000g to_1250g".split()
        ],
        "reasons": ["snapshot realm reason count".split()],
        "files": ["snapshot realm audit_sha256 lots_sha256 frozen_sha256".split()],
        "legacy": ["snapshot realm old verified head chest source_sha256".split()],
    }
    totals = Counter()
    total_slots = [Counter() for _ in SLOTS]
    index = 0
    for name, region, sources, pins in captures():
        root = RAW / name
        classes = pinned(root / "classes.json.gz", pins[1])
        req = pinned(root / "requirements.json.gz", pins[2])
        require(
            classes["sources"] == req["sources"] == [s["sha256"] for s in sources], name
        )
        require(
            classes["versions"] == req["versions"] == ["12.1.0.69587", "12.1.5.70783"],
            "catalog builds",
        )
        catalog = {
            int(k): decide(kinds, req["items"].get(k))
            for k, kinds in classes["items"].items()
        }
        limited = {
            int(k)
            for k, (a, b) in req["items"].items()
            if a and any(map(int, a[10:12]))
        }
        for source in sources:
            realm = source["id"]
            folder = run / str(index)
            index += 1
            summary, slots, reasons, offers, rows = audit(
                folder, name, region, source, catalog, limited, levels
            )
            tables["counts"].append(summary)
            tables["files"].append(
                [
                    name,
                    realm,
                    *[
                        sha256((folder / file).read_bytes()).hexdigest()
                        for file in ("audit.json", "lots.jsonl", "frozen.json")
                    ],
                ]
            )
            for total, slot in zip(total_slots, slots):
                total.update(slot)
            totals.update(reasons)
            record_slots(tables["slots"], name, realm, slots)
            for why, n in sorted(reasons.items()):
                tables["reasons"].append([name, realm, why, n])
            if (name, realm) in OLD:
                tables["legacy"].append(legacy(name, realm, offers, rows))
    record_slots(tables["slots"], "all", "all", total_slots)
    tables["counts"].append(
        ["all", "all", *map(sum, zip(*(r[2:] for r in tables["counts"][1:])))]
    )
    tables["reasons"].extend(
        ["all", "all", why, n] for why, n in sorted(totals.items())
    )
    require(len(tables["legacy"]) == 3, "missing old markets")
    print(tables["counts"][-1], totals)
    out.mkdir(exist_ok=False)
    for name, rows in tables.items():
        with (out / f"{name}.csv").open("x", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)


if __name__ == "__main__":
    if sys.argv[1:] == ["--jobs"]:
        for name, _, sources, _ in captures():
            for source in sources:
                print(f"{name}/{source['id']}/{BUDGET}")
    else:
        check(*map(Path, sys.argv[1:]))
