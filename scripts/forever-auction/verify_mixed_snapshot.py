"""Reproduce the two-slot DEV control using a compact public buyout snapshot."""
import argparse
from copy import deepcopy
import gzip
import json
from pathlib import Path

from auctions import Buyouts
from combat_batches import CombatPool
from loot_sources import add_drops
from market_jobs import demos
from market_search import run
from player_gear import PlayerGear
from variants import MarketCatalog


def reduce_snapshot(source,catalog,player,slots=(1,10)):
    with gzip.open(source) as stream:
        raw = json.load(stream)
    book = Buyouts(raw["auctions"],catalog.resolve)
    # This control can equip at most one copy of each variant. Keep the entire
    # cheapest buyout (including stack size and bonuses), without unrelated lots.
    ids = {book.quote(v,1)[1][0] for v in book.by_item
           if set(player.eligible_slots(catalog.items[v.base])).intersection(slots)}
    rows = [{k:lot[k] for k in ("id","item","quantity","buyout")}
            for lot in raw["auctions"] if lot["id"] in ids]
    return dict(auctions=rows,updated=raw["updated"],house=raw["house"],region=raw["region"])


def verify(database,reference,reports,source=None):
    catalog = MarketCatalog.load(database)
    profile = deepcopy(demos()["mage-fire"])
    gear = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    gear[1],gear[10] = {},{}
    player = PlayerGear(profile,catalog)
    expected = json.loads((reports/"forever-mixed-dev.json").read_bytes())
    path = reports/"forever-mixed-buyouts.json"
    snapshot = reduce_snapshot(source,catalog,player) if source else json.loads(path.read_bytes())
    if (snapshot["house"],snapshot["region"],snapshot["updated"]) != (expected["house"],expected["region"],expected["marketUpdated"]):
        raise ValueError("Market snapshot mismatch")
    book = Buyouts(snapshot["auctions"],catalog.resolve)
    add_drops(book,expected["locations"],player.faction)
    with CombatPool(reference/"score") as engine:
        result = run(engine,profile,catalog,book,player.faction,expected["budgetCopper"],[1,10],"quick")
    for key in ("engineRevision","slots","mode","baselineDps","bestValue","bestDps","scored","domainExhausted"):
        if json.loads(json.dumps(result[key]))!=expected[key]:
            raise ValueError(f"{key} does not match the live job")
    if source:
        path.write_text(json.dumps(snapshot,separators=(",",":"))+"\n")
    print(len(snapshot["auctions"]),"buyouts",result["candidatesPerSlot"],result["visited"],"visited",
          result["scored"],"scored",result["bestValue"]["gainPerGold"],"DPS/gold")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","reference","reports"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--source",type=Path)
    verify(**vars(parser.parse_args()))
