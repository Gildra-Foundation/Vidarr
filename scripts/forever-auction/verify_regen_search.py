"""Replay controlled single-slot DEV searches against both pinned engines."""
import argparse
import json
import math
from copy import deepcopy
from pathlib import Path
from statistics import mean, stdev

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import import_request
from native_loot import compare
from player_gear import PlayerGear, SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, preset, require, run

CASES = (
    ("new", "hunter-marksmanship", 10, "alcaz-prison", 276734, None),
    ("both", "warrior-fury", 10, "alcaz-prison", 276734, 18315),
    ("old", "rogue-combat", 2, "alcaz-prison", 276741, 6461),
    ("cloth", "mage-fire", 7, "city-of-dalaran", 273039, None),
    ("life", "warlock-destruction", 7, "city-of-dalaran", 273039, None),
    ("guard", "shaman-elemental", 15, "shadowfang-keep", None, None),
)


RANGED_CASES = (
    ("mage", "mage-fire", 16, "scholomance", 13938, None),
    ("priest", "priest-shadow", 16, "dire-maul", 18301, None),
    ("rogue", "rogue-combat", 16, "the-deadmines", 285292, None),
    ("warrior", "warrior-fury", 16, "razorfen-kraul", 274160, None),
    ("warlock", "warlock-destruction", 16, "alcaz-prison", 276735, None),
    ("resist", "mage-fire", 16, "sunken-temple", None, None),
    ("hunter", "hunter-marksmanship", 16, "scholomance", None, None),
    ("armor", "rogue-combat", 16, "razorfen-kraul", 274160, None),
)


PIERCING_CASES = (
    ("ring", "mage-fire", 10, "scarlet-monastery", 274295, None),
    ("robe", "mage-fire", 4, "sunken-temple", 10806, None),
    ("crown", "mage-fire", 0, "dire-maul", 18526, None),
    ("shoulder", "mage-fire", 2, "city-of-dalaran", 273051, None),
    ("below", "mage-fire", 4, "blackrock-depths", 11924, None),
    ("wrist", "shaman-elemental", 5, "alcaz-prison", 276736, None),
    ("shadow", "priest-shadow", 10, "scarlet-monastery", 274295, None),
    ("fire", "warlock-destruction", 4, "sunken-temple", 10806, None),
)


def cases(ranged=False, piercing=False):
    for key, spec, slot, zone, ident, old in (PIERCING_CASES if piercing else RANGED_CASES if ranged else CASES):
        profile = control(spec, slot)
        if old:
            profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot] = {"id": old}
        yield key, spec, ident, dict(profile=profile, source="loot", mode="full", locations=[zone], slots=[slot])


def capture(out, before, ranged=False, piercing=False):
    for key, spec, ident, request in cases(ranged, piercing):
        job = run(request)
        row = {k: job[k] for k in FIELDS if k in job}
        (out / (key+".json")).write_text(json.dumps(row, indent=2) + "\n")
        print(key, spec, job["scored"], job["bestDps"]["gain"], flush=True)


def verify(before, out, database, reference, native, live, ranged=False, piercing=False):
    require((reference/"WOWSIMS-REVISION").read_text().strip() == WOWSIMS, "Unexpected WoWSims")
    catalog = MarketCatalog.load(database)
    rows = []
    with Reference(reference/"score") as engine:
        for key, spec, ident, request in cases(ranged, piercing):
            previous = json.loads((before/(key+".json")).read_bytes())
            index, = request["slots"]
            w = previous["bestDps"]
            require(previous["engineRevision"] == WOWSIMS and previous["source"] == "loot"
                    and previous["mode"] == "full" and previous["locations"] == request["locations"]
                    and previous["slots"] == [index] and previous["scored"] == (2 if ident or key=="resist" else 1)
                    and previous["simulationFights"] == 750 * previous["scored"]
                    and previous["domainExhausted"] and not w["lots"], "Unexpected DEV control")
            profile = import_request(request["profile"])
            profile["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
            trial = deepcopy(profile)
            if ident:
                check(w, previous)
                change, = w["changes"]
                gear = trial["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                require(change["item"] == {"id": ident} and change["oldItem"] == gear[index]
                        and change["slot"] == SLOTS[index] and change["acquisition"] == "loot", "Wrong swap")
                gear[index] = {"id": ident}
            else:
                require(not w["changes"] and not previous.get("native") and not w["gain"], "Unexpected winner")
                if key=="resist":
                    trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {"id":10836}
            player, equipped = (PlayerGear(p, catalog) for p in (profile, trial))
            require(player.valid(player.original) and equipped.valid(equipped.original), "Illegal equipment")
            left, right = engine.score(profile), engine.score(trial)
            delta = [y-x for x, y in zip(left, right, strict=True)]
            expected = [mean(left), mean(right), mean(delta), stdev(delta)/math.sqrt(len(delta))]
            actual = [previous["baselineDps"], w["dps"], w["gain"], w["gainStandardError"]]
            require(len(delta) == 750 and all(abs(x-y) < 1e-8 for x, y in zip(expected, actual, strict=True)),
                    "Primary fight samples differ")
            expected_job = previous.copy()
            result = {}
            if ident:
                book = Buyouts([])
                add_drops(book, request["locations"], player.faction)
                try:
                    result = compare(native, spec, player, book, w["changes"], winner=w, slots=[index], verify=True)
                except ValueError as exc:
                    errors = {"life":"Unverified health regeneration trial",
                              "armor":"Unverified passive ranged placement"}
                    require(errors.get(key)==str(exc), str(exc))
                    result = {"unsupported": True}
                else:
                    require(key not in ("life","armor") and result.get("unmodeledHealthPer5") ==
                            catalog.items[ident]["scalingOptions"]["0"].get("hp5"), "Unexpected projection")
                expected_job["native"] = json.loads(json.dumps(result))
                require(previous["native"] == (expected_job["native"] if key == "old" else {"unsupported": True}),
                        "Unexpected previous control")
            if live:
                job = json.loads((out/(key+".json")).read_bytes())
                require(job["revision"] != previous["revision"] and job == expected_job | {"revision": job["revision"]},
                        "Different search or native replay")
                if ident and key not in ("life","armor"):
                    preset(job, spec, "bestDps", "native")
            rows.append(dict(case=key, spec=spec, gain=mean(delta), native=result))
            print(key, mean(delta), result.get("gain", "declined"), flush=True)
    (out/"replay.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--capture", choices=["before", "after"])
    parser.add_argument("--live", action="store_true")
    for flag in ("before", "database", "reference", "native"):
        parser.add_argument("--"+flag, type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--passive-ranged", action="store_true")
    group.add_argument("--piercing", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.capture:
        capture(args.out, args.capture == "before", args.passive_ranged, args.piercing)
    else:
        verify(args.before, args.out, args.database, args.reference, args.native, args.live, args.passive_ranged, args.piercing)
