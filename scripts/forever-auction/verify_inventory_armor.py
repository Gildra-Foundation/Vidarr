"""Reproduce the two legal loadouts for each inventory control, including no gain."""

import argparse
import json
import math
import statistics
from copy import deepcopy
from pathlib import Path

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import import_request
from native_loot import compare
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, require, run

CASES = (
    ("paladin-retribution", 872, 18376),
    ("rogue-combat", 14151, 18376),
    ("druid-balance", 14151, 274432),
    ("warrior-fury", 14151, 11805),
    ("shaman-elemental", 14151, 274432),
)
ZONE = "excavation-site"
FIELDS = (*FIELDS, "inventoryCount", "inventorySkipped", "manualBags")


def request(spec, old, ident):
    profile = control(spec, 14)
    player = profile["raid"]["parties"][0]["players"][0]
    player["name"] = "Control"
    player["equipment"]["items"][14] = {"id": old}
    inventory = {
        "format": "wowsims-bags",
        "edition": "forever",
        "name": "Control",
        "confirmed": True,
        "export": {"items": [{"id": ident}]},
    }
    return {
        "profile": profile,
        "source": "loot",
        "mode": "full",
        "locations": [ZONE],
        "slots": [14],
        "inventory": inventory,
    }


def capture(out):
    for spec, old, ident in CASES:
        job = run(request(spec, old, ident))
        row = {
            "spec": spec,
            "foreignGuestHTTP": 404,
            **{k: job[k] for k in FIELDS if k in job},
        }
        (out / f"{spec}.json").write_text(json.dumps(row, indent=2) + "\n")
        print(spec, job["bestDps"]["gain"], flush=True)


def verify(before, out, database, reference, native, live):
    require(
        (reference / "WOWSIMS-REVISION").read_text().strip() == WOWSIMS,
        "Incorrect WoWSims",
    )
    catalog = MarketCatalog.load(database)
    rows = []
    with Reference(reference / "score") as engine:
        for spec, old, ident in CASES:
            prior = json.loads((before / f"{spec}.json").read_bytes())
            profile = import_request(request(spec, old, ident)["profile"])
            player = PlayerGear(profile, catalog)
            book = Buyouts([])
            add_drops(book, [ZONE], player.faction)
            book.inventory = [{"id": ident}]
            require(
                not any(
                    14 in player.eligible_slots(catalog.items[v.base])
                    for v in book.drops
                ),
                "Unexpected dungeon competitor",
            )
            require(
                prior["spec"] == spec
                and prior["inventoryCount"] == 1
                and not prior["inventorySkipped"]
                and prior["manualBags"]
                and prior["source"] == "loot"
                and prior["locations"] == [ZONE]
                and prior["slots"] == [14]
                and prior["domainExhausted"]
                and prior["mode"] == "full"
                and prior["scored"] == 2
                and prior["simulationFights"] == 1500
                and prior["engineRevision"] == WOWSIMS,
                "Wrong DEV control",
            )
            profile["simOptions"] = {
                "iterations": 750,
                "randomSeed": "3241701",
                "useLabeledRands": True,
            }
            trial = deepcopy(profile)
            trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][14] = {
                "id": ident
            }
            a, b = engine.score(profile), engine.score(trial)
            delta = [y - x for x, y in zip(a, b, strict=True)]
            gain = statistics.mean(delta)
            error = statistics.stdev(delta) / math.sqrt(750)
            w = prior["bestDps"]
            require(
                abs(statistics.mean(a) - prior["baselineDps"]) < 1e-8,
                "Different baseline",
            )
            expected = None
            if spec == "paladin-retribution":
                require(
                    gain <= 0
                    and w["changes"] == []
                    and w["gain"] == 0
                    and w["dps"] == prior["baselineDps"]
                    and "native" not in prior,
                    "Wrong no-upgrade result",
                )
            else:
                check(w, prior)
                require(
                    abs(gain - w["gain"]) < 1e-8
                    and abs(error - w["gainStandardError"]) < 1e-8
                    and prior["native"] == {"unsupported": True},
                    "Different primary result",
                )
                (change,) = w["changes"]
                require(
                    change["acquisition"] == "owned"
                    and change["item"] == {"id": ident}
                    and not change.get("sources")
                    and not w["purchases"],
                    "Incorrect acquisition",
                )
                try:
                    expected = compare(
                        native,
                        spec,
                        player,
                        book,
                        w["changes"],
                        winner=w,
                        slots=[14],
                        verify=True,
                    )
                except ValueError as exc:
                    require(
                        spec == "rogue-combat"
                        and str(exc) == "Unverified bonus armor placement",
                        str(exc),
                    )
                    expected = {"unsupported": True}
                require(
                    bool(expected.get("unsupported")) == (spec == "rogue-combat"),
                    "Wrong native coverage",
                )
            if live:
                actual = json.loads((out / f"{spec}.json").read_bytes())
                require(
                    actual["revision"] != prior["revision"]
                    and actual.get("native") == json.loads(json.dumps(expected)),
                    "Wrong release or native estimate",
                )

                def primary(job):
                    return {
                        k: v for k, v in job.items() if k not in ("revision", "native")
                    }

                require(primary(prior) == primary(actual), "Changed primary result")
            rows.append(
                {
                    "spec": spec,
                    "old": old,
                    "item": ident,
                    "gain": gain,
                    "error": error,
                    "native": expected,
                }
            )
            print(spec, gain, flush=True)
    (out / "inventory-replay.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--capture", action="store_true")
    p.add_argument("--live", action="store_true")
    for flag in ("before", "database", "reference", "native"):
        p.add_argument("--" + flag, type=Path)
    args = p.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    if args.capture:
        capture(args.out)
    else:
        verify(
            args.before, args.out, args.database, args.reference, args.native, args.live
        )
