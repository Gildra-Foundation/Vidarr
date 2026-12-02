"""Compare the bounded auction picker with direct fights on two frozen market slices."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
from itertools import product
import json
from pathlib import Path
import statistics
import time

from auctions import Buyouts, COPPER_PER_GOLD, EquipLimits, equipment, exhaustive, with_gear
from calibrate import Scorer, SLOTS, digest, measure, preset
from market_stats import market_components
from slot_ratings import write_archive, provenance

SPECS = ("warrior-fury", "paladin-retribution", "hunter-marksmanship", "rogue-combat",
         "priest-shadow", "shaman-elemental", "mage-fire", "warlock-destruction", "druid-feral-dps")
SLOTS_UNDER_TEST = ("neck", "back", "wrist")
CLASS_ID = dict(zip(("Warrior","Paladin","Hunter","Rogue","Priest","Shaman","Mage","Warlock","Druid"),
                    (1,2,3,4,5,7,8,9,11), strict=True))
HASH_DB = "1981c5fcee1e10265ba90436df9411c251892d39212f5aff98e3de3b44985234"
BUDGET = 10_000 * COPPER_PER_GOLD


def read_catalog(bundle, database):
    contents = database.read_bytes()
    if hashlib.sha256(contents).hexdigest() != HASH_DB:
        raise ValueError("Unexpected WoWSims catalog revision")
    records = {r["id"]:r for r in json.loads(contents)["items"]}
    native = {i["id"]:i for i in json.loads((bundle/"data/items.json").read_bytes())["items"]}
    rules = json.loads((bundle/"data/spec-bootstrap.json").read_bytes())["equipment_rules"]
    return records, native, rules


def verified_base(slot, item, source):
    if slot not in item["equipSlots"] or item["name"] != source["name"]:
        return False
    if item.get("effects") or item.get("set") or item.get("simulationAvailability") == "excluded":
        return False
    if any(source.get(k) for k in ("setId", "setName", "itemEffects", "procRate", "randomSuffixOptions",
                                   "areaTypes", "mobTypes", "creatureFamilies", "pseudoStats")):
        return False
    scaling = source["scalingOptions"]
    if set(scaling) != {"0"} or any(scaling["0"].get(k) for k in ("areaStats", "mobTypeStats", "weaponSkills")):
        return False
    raw = scaling["0"].get("stats", {})
    # Freeze this experiment's initial stat scope for replay as market coverage grows.
    if not raw.keys() <= {"0", "1", "2", "3", "13", "25", "27"}:
        return False
    try:
        stats = market_components(raw, "spec")
    except ValueError:
        return False
    return bool(stats) and stats == item["stats"]


def market_slice(bundle, database, path, house):
    records, native, _ = read_catalog(bundle, database)
    raw = gzip.decompress(path.read_bytes())
    doc = json.loads(raw)
    if doc.get("house", house) != house:
        raise ValueError("Wrong auction house")
    book = Buyouts(doc["auctions"])
    slots = {slot:sorted(i for i in records.keys() & native.keys() & book.by_item.keys()
                         if verified_base(slot, native[i], records[i])) for slot in SLOTS_UNDER_TEST}
    included = {i for ids in slots.values() for i in ids}
    rows = [r for r in doc["auctions"] if r["item"].get("id") in included]
    return dict(region="EU", house=house, updated=doc["updated"], slots=slots, lots=rows,
                snapshotSha256=hashlib.sha256(raw).hexdigest(), sourceLotCount=len(doc["auctions"]),
                sourceCounts=dict(book.counts))


def wearable(item, source, cls, race, rules):
    faction = rules["race_factions"][race]
    tooltip = [line["label"] for line in item.get("tooltip", [])]
    for line in tooltip:
        if line.startswith("Classes:") and cls not in [s.strip() for s in line[8:].split(",")]:
            return False
        if line.startswith("Requires ") and not line.startswith("Requires Level "):
            return False
    return (source.get("armorType",0) <= rules["armor_max"][cls]+1
            and (item["subclass"] not in rules["armor_order"]
                 or rules["armor_order"].index(item["subclass"]) <= rules["armor_max"][cls])
            and (not source.get("classAllowlist") or CLASS_ID[cls] in source["classAllowlist"])
            and (not item.get("allowedClasses") or cls in item["allowedClasses"])
            and source.get("factionRestriction",0) in (0, {"Alliance":1,"Horde":2}[faction])
            and item.get("faction", faction) == faction and not source.get("requiredProfession")
            and max(source.get("reqLvl",0), item.get("requiredLevel",0)) <= 60)


def reference(scorer, engine, profile, options, case):
    # These three slots have disjoint items, no owned spare copies or group limits.
    # For one copy per slot, the cheapest whole listing determines its receipt.
    prices = {}
    for r in case["lots"]:
        if set(r["item"]) != {"id"} or r.get("buyout", 0) <= 0:
            continue
        i = r["item"]["id"]
        prices[i] = min(prices.get(i, (r["buyout"],r["id"])), (r["buyout"],r["id"]))
    values = {}
    slots = list(options)
    base = statistics.mean(scorer.score(engine, profile)["scores"])
    for ids in product(*[[0, *options[s]] for s in slots]):
        price = sum(prices[i][0] for i in ids if i)
        if price > BUDGET:
            continue
        picks = dict(zip(slots, ids, strict=True))
        if engine == "paladin":
            inp = dict(profile, gear={**profile["gear"], **picks})
        else:
            changes = [dict(slot=SLOTS[s],id=i) for s,i in picks.items() if i]
            inp = dict(profile, gear_slots=profile["gear_slots"] + changes)
        dps = statistics.mean(scorer.score(engine, inp)["scores"]) if any(ids) else base
        values[ids] = dict(dps=dps, copper=price, lots=tuple(sorted(prices[i][1] for i in ids if i)),
                           gainPerGold=(dps-base)*COPPER_PER_GOLD/price if price else None)
    best = min(values, key=lambda ids:(-values[ids]["dps"],values[ids]["copper"],ids))
    positive = [ids for ids,r in values.items() if r["gainPerGold"] and r["gainPerGold"] > 0]
    value = min(positive, default=None, key=lambda ids:(-values[ids]["gainPerGold"], -values[ids]["dps"],
                                                        values[ids]["copper"],ids))
    return values, best, value


def compare(bundle, catalog, spec, case):
    records,native,rules = catalog
    engine, profile = preset(bundle/"data",spec)
    cls = spec.split("-")[0].title()
    gear = equipment(engine,profile)
    for slot in SLOTS_UNDER_TEST:
        gear[slot] = 0
    profile = with_gear(engine, profile, gear)
    profile.update(duration=120, iterations=64, seed={110:709101,111:921101}[case["house"]])
    opts = {slot:[i for i in case["slots"][slot] if wearable(native[i], records[i], cls, profile["race"], rules)]
            for slot in SLOTS_UNDER_TEST}
    admitted = [i for ids in opts.values() for i in ids]
    if (len(admitted) != len(set(admitted)) or set(admitted) & set(gear.values())
            or any(records[i].get("limitCategory") for i in admitted)):
        raise ValueError("Reference fixture must have independent purchases per slot")
    if any(not opts[s] for s in SLOTS_UNDER_TEST):
        raise ValueError("Missing real lot for a test slot")
    times = {}
    mark = time.monotonic()
    with Scorer(bundle) as scorer:
        stats = sorted({stat for i in admitted for stat in native[i]["stats"]})
        # Probe one fixed occupied item on this exact profile. Weights only order fights.
        probes = measure(scorer, engine, profile, ["head"], stats, [4], [509301], 32)
        weights = {r["stat"]:r["dpsPerUnit"] for r in probes["weights"]}
        times["weightSeconds"] = time.monotonic()-mark
        def priority(slot, i):
            return sum(weights[k]*v for k,v in native[i]["stats"].items()) if i else 0
        captured = {}
        start = time.monotonic()
        def record(row, best, value):
            if value and "firstPositiveSeconds" not in times:
                times["firstPositiveSeconds"] = time.monotonic()-start
            captured[row["choice"]] = row
        result = exhaustive(scorer, engine, profile, opts, Buyouts(case["lots"]), EquipLimits(records),
                            BUDGET, priority=priority, on_result=record)
        times["searchSeconds"] = time.monotonic()-start
    start = time.monotonic()
    with Scorer(bundle) as independent:
        reference_rows, best, value = reference(independent,engine,profile,opts,case)
    times["referenceSeconds"] = time.monotonic()-start
    if set(captured) != set(reference_rows):
        raise ValueError(f"{spec} missing or extra candidates")
    for choice, expected in reference_rows.items():
        if any(captured[choice][key] != val for key,val in expected.items()):
            raise ValueError(f"{spec} {choice} diverges from reference {expected} {captured[choice]}")
    if result["bestDps"]["choice"] != best or (result["bestValue"] and result["bestValue"]["choice"]) != value:
        raise ValueError(f"{spec} recommendation differs")
    return dict(house=case["house"], spec=spec, profile=profile, profileHash=digest(profile),
                options=opts, weights=weights, weightFights=32*(len(weights)+1), budgetCopper=BUDGET,
                results=result, referenceFights=len(reference_rows)*profile["iterations"],
                candidatesHash=digest(sorted((list(ids), v) for ids,v in reference_rows.items()))), times


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle",type=Path)
    parser.add_argument("database",type=Path)
    parser.add_argument("fixture",type=Path)
    parser.add_argument("report",type=Path)
    parser.add_argument("--snapshots",type=Path,nargs=2,metavar=("EU110","EU111"))
    parser.add_argument("--check",action="store_true")
    parser.add_argument("--timings",type=Path)
    args = parser.parse_args()
    if args.snapshots:
        cases = [market_slice(args.bundle,args.database,p,house)
                 for p,house in zip(args.snapshots,(110,111),strict=True)]
        if args.check:
            if cases != json.loads(gzip.decompress(args.fixture.read_bytes())):
                raise ValueError("Market slice has changed")
        else:
            write_archive(args.fixture, cases)
    else:
        cases = json.loads(gzip.decompress(args.fixture.read_bytes()))
    catalog = read_catalog(args.bundle,args.database)
    jobs = [(s,c) for c in cases for s in SPECS]
    def run(job):
        s,c = job
        r,t = compare(args.bundle,catalog,s,c)
        print(c["house"],s,r["results"]["counts"],flush=True)
        return r,t
    with ThreadPoolExecutor(2) as pool:
        out = list(pool.map(run,jobs))
    report = dict(cases=[r for r,t in out], catalogSha256=HASH_DB, binaryAndData=provenance(args.bundle))
    if args.check:
        if json.loads(json.dumps(report)) != json.loads(gzip.decompress(args.report.read_bytes())):
            raise ValueError("Results diverged from archived controls")
    else:
        write_archive(args.report, report)
    if args.timings:
        args.timings.write_text(json.dumps([dict(house=r["house"],spec=r["spec"],**t) for r,t in out], indent=2))


if __name__ == "__main__":
    main()
