"""Offline Gear Picker adapter for the WoWSims Fire Mage control."""
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts/forever-auction"))
from market_jobs import demos
from market_search import Buyouts, CombatPool, MarketCatalog, run

profile = demos()["mage-fire"]
equipment = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
equipment[1] = {}
fixture = HERE / "forever.json"
data = json.load(sys.stdin)
live = data.get("live")
record = "--record" in sys.argv
samples = {}


class Replay:
    def score(self, request):
        items = request["raid"]["parties"][0]["players"][0]["equipment"]["items"]
        key = str(items[1].get("id", 0))
        if record:
            samples[key] = engine.score(request)
        return samples[key]


def search(scorer):
    lots = [dict(id=i, item={"id": row["item"]}, quantity=1, buyout=row["price"] * 10000)
            for i, row in enumerate(data["offers"], 1)]
    return run(scorer, profile, catalog, Buyouts(lots, catalog.resolve), 1,
               data["budget"] * 10000, [1], "full", 150, direct_small=True)


if live or record:
    database = Path(os.environ["FOREVER_DB"])
    catalog = MarketCatalog.load(database)
    with CombatPool(Path(os.environ["FOREVER_SCORE"])) as engine:
        result = search(Replay() if record else engine)
    if record:
        db = json.loads(database.read_bytes())
        ids = {x.get("id") for x in equipment} | {x["item"] for x in data["offers"]}
        enchants = {x.get("enchant") for x in equipment}
        subset = dict(items=[x for x in db["items"] if x["id"] in ids],
                      enchants=[x for x in db["enchants"] if x.get("effectId") in enchants],
                      samples=samples)
        fixture.write_text(json.dumps(subset, separators=(",", ":"))+"\n")
else:
    db = json.loads(fixture.read_bytes())
    catalog = MarketCatalog(db["items"], [], db["enchants"])
    samples = db["samples"]
    result = search(Replay())
print(json.dumps({key:result[key] for key in ("bestDps", "bestValue", "baselineDps", "scored")}))
