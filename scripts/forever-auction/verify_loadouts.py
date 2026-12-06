"""Compare both search modes against independent complete loadouts on frozen EU buyouts."""
import argparse
from copy import deepcopy
import gzip
import itertools
import json
from pathlib import Path
import statistics
import tempfile
from market_jobs import Jobs, WeightCache

from auctions import Buyouts
from combat_batches import CombatPool
from inventory import WOWSIMS
from market_jobs import demos
from market_search import import_request, run
from player_gear import PlayerGear, RULES, SLOTS, Worn
from variants import MarketCatalog

DATA = Path(__file__).with_name("benchmarks")
BUDGET = 100_000_000


def cases(catalog):
    with gzip.open(DATA/"extra-specs.json.gz") as f:
        profiles = demos() | json.load(f)
    with gzip.open(DATA/"loadout-markets.json.gz") as f:
        markets = json.load(f)
    specs = set()
    for name, profile in profiles.items():
        market = markets[name]
        request = import_request(profile)
        request["encounter"].update(duration=24, durationVariation=0)
        items = request["raid"]["parties"][0]["players"][0]["equipment"]["items"]
        for slot, item in market["start"]:
            items[slot] = item
        player = PlayerGear(request, catalog)
        specs.add(player.spec)
        assert len(items) == 17 and market["house"] == {1:111, 2:113}[player.faction]
        yield name, request, player, market
    assert specs == set(RULES["specs"])


def enumerate_loadouts(player, market):
    # Each fixture offers one whole lot per distinct armor slot. The player
    # also owns two rings, trinkets and, where legal, interchangeable weapons.
    offers = []
    for (slot, _), lot in zip(market["start"], market["auctions"], strict=True):
        entry = lot["item"]
        worn = Worn(entry["id"], entry.get("bonus_lists", [0])[0])
        assert player.eligible_slots(player.catalog.items[worn.base]) == (slot,)
        assert lot["quantity"] == 1 and worn not in player.owned
        offers.append((slot, worn, lot["buyout"], lot["id"]))
    swaps = []
    for left in (10, 12, 14):
        a, b = player.original[left:left+2]
        if (a.base and b.base and left in player.eligible_slots(player.catalog.items[b.base])
                and left+1 in player.eligible_slots(player.catalog.items[a.base])):
            swaps.append(left)
    for mask in itertools.product((False, True), repeat=len(offers)+len(swaps)):
        gear = list(player.original)
        price, ids = 0, []
        for take, (slot, item, cost, lot) in zip(mask, offers):
            if take:
                gear[slot] = item
                price += cost
                ids.append(lot)
        if price > BUDGET:
            continue
        for take, left in zip(mask[len(offers):], swaps, strict=True):
            if take:
                gear[left:left+2] = reversed(gear[left:left+2])
        yield tuple(gear), price, sorted(ids)


def oracle(engine, request, player, market):
    rows = list(enumerate_loadouts(player, market))
    jobs = []
    for gear, _, _ in rows:
        trial = deepcopy(request)
        trial["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
        trial["raid"]["parties"][0]["players"][0]["equipment"]["items"] = [x.proto() for x in gear]
        jobs.append(trial)
    scores = list(map(statistics.mean, engine.score_many(jobs)))
    assert scores[0] > 0
    results = []
    for (gear, price, lots), damage in zip(rows, scores, strict=True):
        efficiency = (damage-scores[0])*10000/price if price and damage>scores[0] else None
        results.append(dict(gear=gear, copper=price, lots=lots, dps=damage, gainPerGold=efficiency))
    def order(row):
        return -row["dps"], row["copper"], row["gear"]
    best = min(results, key=order)
    value = min((r for r in results if r["gainPerGold"] is not None),
                key=lambda r: (-r["gainPerGold"], *order(r)), default=None)
    for winner in (best, value):
        if winner and isinstance(winner["gear"], tuple):
            winner["gear"] = [x.proto() for x in winner["gear"]]
    return dict(scored=len(results), baseline=scores[0], bestDps=best, bestValue=value)


def verify(engine, request, player, market, expected):
    book = Buyouts(market["auctions"],player.catalog.resolve)
    with tempfile.TemporaryDirectory() as state:
        jobs = Jobs(state)
        jobs.initialize()
        cache = WeightCache(jobs,"control","frozen")
        def search(mode):
            return run(engine,request,player.catalog,book,player.faction,BUDGET,mode=mode,weight_cache=cache)
        quick = search("quick")
        full = search("full")
    assert full["domainExhausted"] and full["scored"] == expected["scored"], (full["scored"],expected["scored"])
    assert full["baselineDps"] == expected["baseline"]
    for key in ("bestDps","bestValue"):
        assert quick[key] == full["quickComparison"][key], (key,quick[key],full["quickComparison"][key])
        winner, actual = expected[key], full[key]
        if winner is None:
            assert actual is None
            continue
        gear = list(player.original)
        for change in actual["changes"]:
            gear[SLOTS.index(change["slot"])] = Worn.from_item(change["item"])
        assert [x.proto() for x in gear] == winner["gear"], (key, actual, winner)
        for field in ("copper","dps","gainPerGold"):
            assert actual[field] == winner[field], (key,field,actual[field],winner[field])
        assert sorted(actual["lots"]) == winner["lots"]
    return dict(spec=player.spec,quick=quick["bestDps"]["dps"],full=full["bestDps"]["dps"],
                quickCount=quick["scored"],fullCount=full["scored"],
                quickSeconds=quick["elapsedSeconds"],remainingSeconds=full["elapsedSeconds"],
                quickFights=quick["simulationFights"],additionalFights=full["simulationFights"],
                quickValue=(quick["bestValue"] or {}).get("gainPerGold"),
                fullValue=(full["bestValue"] or {}).get("gainPerGold"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--oracle", action="store_true")
    args = parser.parse_args()
    assert (args.bundle/"WOWSIMS-REVISION").read_text().strip() == WOWSIMS
    args.output.mkdir(exist_ok=True, parents=True)
    with CombatPool(args.bundle/"score") as engine:
        for name, request, player, market in cases(MarketCatalog.load(args.database)):
            path = args.output/(name+".json")
            if args.oracle:
                result = oracle(engine, request, player, market)
                path.write_text(json.dumps(result))
                print(name, result["scored"], flush=True)
            else:
                report = verify(engine, request, player, market, json.loads(path.read_text()))
                print(json.dumps(report), flush=True)
