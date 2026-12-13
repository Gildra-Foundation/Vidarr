"""Structural smoke test. Never use these short engine probes to rank gear."""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from auctions import Buyouts
from inventory import WOWSIMS
from loot_catalog import VERIFIED
from loot_sources import add_drops, locations
from market_jobs import demos, import_request
from player_gear import PlayerGear, Worn, SLOTS
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog

ITERATIONS = 2


def profiles(catalog):
    controls = deepcopy(demos())
    horde = deepcopy(controls["warrior-fury"])
    horde["raid"]["parties"][0]["players"][0]["race"] = "RaceOrc"
    controls["warrior-fury-orc-control"] = horde
    for name, profile in controls.items():
        request = import_request(profile)
        request["simOptions"] = dict(iterations=ITERATIONS, randomSeed="3241701", useLabeledRands=True)
        yield name, PlayerGear(request, catalog)


def candidates(player, book):
    for variant, sources in book.drops.items():
        item = player.catalog.items[variant.base]
        for slot in player.eligible_slots(item):
            gear = list(player.original)
            gear[slot] = Worn(variant.base, variant.suffix)
            if slot == 14 and item.get("handType") == 4:
                gear[15] = Worn()
            if player.valid(gear) and player.receipt(gear, book, 0) == (0, ()):
                yield variant.base, slot, gear, sources
                break


def verify(bundle, database, report):
    catalog = MarketCatalog.load(database)
    from raid_engine import check_bundle, combat_catalog
    check_bundle(bundle)
    catalog = combat_catalog(bundle, catalog)
    zones = [slug for slug, zone in locations().items() if zone["drops"]]
    missing = {(slug, row["id"], row["npcId"]) for slug in zones for row in locations()[slug]["drops"]}
    players = dict(profiles(catalog))
    domain = {}
    for name, player in players.items():
        book = Buyouts([])
        add_drops(book, zones, player.faction)
        for ident, slot, gear, sources in candidates(player, book):
            domain.setdefault(ident, []).append((name, slot, gear, sources))
    rows = []
    used = Counter()
    with Reference(bundle/"score") as engine, Reference(bundle/"score") as repeat:
        for ident, options in sorted(domain.items(), key=lambda pair: (len(pair[1]), pair[0])):
            name, slot, gear, sources = min(options, key=lambda x: (-len(x[3]), used[x[0]], x[0]))
            player = players[name]
            first = player.fight(engine, gear)
            # Round trip through the profile parser. Fail if identity, slot or exact modifiers changed.
            if PlayerGear(player.request, catalog).original != tuple(gear):
                raise ValueError(f"Unstable gear round trip for {ident}")
            second = repeat.score(player.request)
            if first != second or not all(score > 0 for score in first):
                raise ValueError(f"Unstable or empty samples for {ident}")
            used[name] += 1
            for src in sources:
                missing.discard((src["location"], ident, src["npcId"]))
            rows.append(dict(id=ident, slot=SLOTS[slot], profile=name, faction=player.faction,
                             clearedOffhand=slot==14 and bool(player.original[15].base) and not gear[15].base,
                             routes=[[src["location"],src["npcId"]] for src in sources],
                             sampleHash=hashlib.sha256(json.dumps(first).encode()).hexdigest()))
            if len(rows) % 100 == 0:
                print(len(rows), "items replayed", flush=True)
    data = dict(engine=catalog.engine_revision, catalog=hashlib.sha256((bundle/"db.json").read_bytes()).hexdigest(), loot=hashlib.sha256(VERIFIED.read_bytes()).hexdigest(),
                iterations=ITERATIONS, seed=3241701, scope="Compatibility and repeatability only. Not a DPS estimate.",
                additionalControl="warrior-fury with RaceOrc for Horde-only drops",
                profiles=used, rows=rows, missing=sorted(missing))
    report.write_text(json.dumps(data, indent=2) + "\n")
    print(len(rows), "items,", len(missing), "unverified routes", flush=True)
    if missing:
        raise ValueError("Some loot sources were not exercised")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "database", "report"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    verify(**vars(args))
