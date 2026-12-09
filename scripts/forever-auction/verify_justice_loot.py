"""Enumerate every Blackrock Depths trinket, then replay primary and preset results."""
import argparse
import json
import math
from pathlib import Path
from statistics import mean, stdev

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import import_request
from native_loot import compare
from player_gear import PlayerGear, Worn, SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, preset, require, run

CONTROLS = (("warrior-fury", 12, 0), ("rogue-combat", 12, 0), ("paladin-retribution", 13, 0),
            ("warrior-fury", 13, 273298), ("paladin-retribution", 12, 274615), ("rogue-combat", 13, 0))


def cases():
    for spec, index, old in CONTROLS:
        profile = control(spec, index)
        if old:
            profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {"id": old}
        yield f"{spec}-{index}", spec, index, dict(profile=profile, source="loot", mode="full",
                                                  locations=["blackrock-depths"], slots=[index])


def capture(folder):
    folder.mkdir(exist_ok=True, parents=True)
    for name, _, _, request in cases():
        job = run(request)
        row = {k: job[k] for k in FIELDS if k in job}
        (folder / (name + ".json")).write_text(json.dumps(row, indent=2) + "\n")
        print(name, job["scored"], job["bestDps"]["gain"], job.get("native", {}).get("gain"), flush=True)


def inputs(body, catalog):
    request = import_request(body["profile"])
    request["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
    player = PlayerGear(request, catalog)
    book = Buyouts([])
    add_drops(book, body["locations"], player.faction)
    return player, book


def reference(args, catalog):
    report = {}
    require((args.reference / "WOWSIMS-REVISION").read_text().strip() == WOWSIMS, "Different WoWSims build")
    with Reference(args.reference / "score") as engine:
        for name, spec, index, body in cases():
            player, book = inputs(body, catalog)
            base = player.fight(engine, player.original)
            require(len(base) == 750 and player.valid(player.original), "Invalid baseline")
            trials = {}
            for variant in book.drops:
                ident = variant.base
                if index not in player.eligible_slots(catalog.items[ident]):
                    continue
                gear = list(player.original)
                gear[index] = Worn(ident, variant.suffix)
                if not player.valid(gear):
                    continue
                require(player.receipt(gear, book, 0) == (0, ()), "Missing free drop")
                scores = player.fight(engine, gear)
                delta = [y-x for x, y in zip(base, scores, strict=True)]
                trials[ident] = dict(dps=mean(scores), gain=mean(delta), error=stdev(delta)/math.sqrt(750))
            expected = {11810, 11819, 11832}
            if name != "rogue-combat-13":
                expected.add(11815)
            require(trials.keys() == expected, "Unexpected trinket pool or unique item")
            report[name] = dict(baseline=mean(base), trials=trials)
            print(name, len(trials), flush=True)
    (args.folder / "reference.json").write_text(json.dumps(report, indent=2) + "\n")


def verify(args, catalog):
    report = json.loads((args.folder / "reference.json").read_bytes())
    for name, spec, index, body in cases():
        previous, current = [json.loads((args.folder / stage / (name + ".json")).read_bytes())
                             for stage in ("before", "after")]
        player, book = inputs(body, catalog)
        base = report[name]["baseline"]
        trials = report[name]["trials"]
        winner = current["bestDps"]
        def primary(job):
            return {k: v for k, v in job.items() if k not in ("revision", "native")}

        require(primary(previous) == primary(current) and current["revision"] == args.revision
                and previous["revision"] != args.revision and current["engineRevision"] == WOWSIMS
                and current["scored"] == len(trials)+1 and current["simulationFights"] == current["scored"]*750
                and current["domainExhausted"] and current["slots"] == [index] and current["mode"] == "full"
                and current["locations"] == body["locations"] and abs(base-current["baselineDps"]) < 1e-8,
                "Unexpected search domain")
        eligible = {i: row for i, row in trials.items() if row["gain"] > 1.96*row["error"]}
        if not eligible:
            require(not winner["changes"] and not winner["gain"] and "native" not in current
                    and "native" not in previous and name == "rogue-combat-13", "Spurious upgrade")
            continue
        best = max(eligible, key=lambda i: eligible[i]["dps"])
        row = eligible[best]
        check(winner, current)
        swap, = winner["changes"]
        require(swap["item"] == {"id": int(best)} and swap["slot"] == SLOTS[index]
                and swap["oldItem"] == player.original[index].proto() and swap["acquisition"] == "loot"
                and all(abs(winner[k] - row[v]) < 1e-8 for k, v in
                        (("gain", "gain"), ("dps", "dps"), ("gainStandardError", "error"))),
                "Primary winner mismatch")
        if name == "rogue-combat-13":
            require(best != "11815" and previous.get("native") == current.get("native"), "Duplicate trinket")
            continue
        require(best == "11815" and [s["npcId"] for s in swap["sources"]] == [9019]
                and previous["native"] == {"unsupported": True}, "Wrong source or prior scope")
        preset(current, spec, "bestDps", "native")
        direct = compare(args.bundle, spec, player, book, winner["changes"], winner=winner,
                         slots=[index], verify=True)
        require(current["native"] == json.loads(json.dumps(direct)), "Different preset replay")
        print(name, row["gain"], direct["gain"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("capture", "reference", "verify"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--revision")
    for key in ("database", "reference", "bundle"):
        parser.add_argument("--" + key, type=Path)
    args = parser.parse_args()
    if args.action == "capture":
        capture(args.folder)
    else:
        (reference if args.action == "reference" else verify)(args, MarketCatalog.load(args.database))
