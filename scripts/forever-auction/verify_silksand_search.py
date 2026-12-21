"""Reproduce the complete Zul'Farrak off-hand searches and verify single-slot secondary estimates."""
import argparse
import json
from pathlib import Path
from statistics import mean

from auctions import Buyouts
from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import import_request
from native_loot import compare
from player_gear import PlayerGear, Worn
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, require, run

MAINS = {"mage-fire": 22383, "rogue-combat": 12584, "warlock-destruction": 22383, "warrior-fury": 12584}


def body(spec):
    profile = control(spec, 15)
    profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][14] = {"id": MAINS[spec]}
    return dict(profile=profile, source="loot", mode="full", locations=["zul-farrak"], slots=[15])


def inputs(spec, catalog):
    request = import_request(body(spec)["profile"])
    request["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
    player = PlayerGear(request, catalog)
    require(player.valid(player.original), "Illegal main hand")
    book = Buyouts([])
    add_drops(book, ["zul-farrak"], player.faction)
    return player, book


def capture(folder):
    folder.mkdir(exist_ok=True, parents=True)
    for spec in MAINS:
        job = run(body(spec))
        data = {k: job[k] for k in FIELDS if k in job}
        (folder/(spec+".json")).write_text(json.dumps(data, indent=2)+"\n")
        print(spec, job["scored"], job["bestDps"]["gain"], job.get("native", {}).get("gain"), flush=True)


def reference(args, catalog):
    require((args.reference/"WOWSIMS-REVISION").read_text().strip() == WOWSIMS, "Wrong reference")
    report = {}
    with Reference(args.reference/"score") as engine:
        for spec, main in MAINS.items():
            player, book = inputs(spec, catalog)
            base = player.fight(engine, player.original)
            require(len(base) == 750, "Incomplete reference")
            trials = {}
            for variant in book.drops:
                ident = variant.base
                if 15 not in player.eligible_slots(catalog.items[ident]):
                    continue
                gear = list(player.original)
                gear[15] = Worn(ident, variant.suffix)
                if not player.valid(gear):
                    continue
                require(player.receipt(gear, book, 0) == (0, ()) and ident not in trials, "Missing or duplicate drop")
                scores = player.fight(engine, gear)
                trials[ident] = dict(scores=digest(scores), dps=mean(scores), **paired(base, scores, 1))
            report[spec] = dict(main=main, base=digest(base), dps=mean(base), trials=trials)
            print(spec, len(trials), flush=True)
    (args.folder/"reference.json").write_text(json.dumps(report, indent=2))


def verify(args, catalog):
    controls = json.loads((args.folder/"reference.json").read_bytes())
    proof = {}
    for spec in MAINS:
        player, book = inputs(spec, catalog)
        old = json.loads((args.folder/"before"/(spec+".json")).read_bytes())
        expected, trials = controls[spec], controls[spec]["trials"]
        require(old["engineRevision"] == WOWSIMS and old["domainExhausted"] and old["slots"] == [15]
                and old["locations"] == ["zul-farrak"] and old["mode"] == "full" and old["source"] == "loot"
                and old["scored"] == len(trials)+1 and old["simulationFights"] == old["scored"]*750
                and abs(old["baselineDps"]-expected["dps"]) < 1e-8 and "15964" in trials, "Different domain")
        valid = [i for i, t in trials.items() if t["dpsPerUnit"] > 1.96*t["standardError"]]
        winner = old["bestDps"]
        if valid:
            best = max(valid, key=lambda i: trials[i]["dps"])
            check(winner, old)
            swap, = winner["changes"]
            require(best == ("15964" if spec == "mage-fire" else "9379") and swap["oldItem"] == {}
                    and swap["item"] == {"id": int(best)} and swap["slot"] == "OffHand"
                    and abs(trials[best]["dpsPerUnit"]-winner["gain"]) < 1e-8
                    and abs(trials[best]["standardError"]-winner["gainStandardError"]) < 1e-8, "Different winner")
        else:
            require(spec == "warlock-destruction" and not winner["changes"] and not winner["gain"],
                    "Unsupported gain")
        swap = {"slot": "OffHand", "item": {"id": 15964}}
        direct = compare(args.bundle, spec, player, book, [swap], empty=True, verify=True)
        require(direct["changes"] == {"off_hand": 15964} and direct["emptySlots"] == ["off_hand"]
                and direct["preset"] == spec and direct["iterations"] == 750, "Wrong held item result")
        if spec == "mage-fire":
            require(old["native"] == {"unsupported": True} and
                    [s["npcId"] for s in winner["changes"][0]["sources"]] == [7272], "Different old result")
            require(compare(args.bundle, spec, player, book, winner["changes"], winner=winner, slots=[15]) == direct,
                    "Unverified winning receipt")
        if args.revision:
            current = json.loads((args.folder/"after"/(spec+".json")).read_bytes())
            change = {"native": json.loads(json.dumps(direct))} if spec == "mage-fire" else {}
            require(old["revision"] != args.revision and current == old | change | {"revision": args.revision},
                    "Different DEV replay")
        proof[spec] = direct
        print(spec, direct["gain"], flush=True)
    name = "replay" if args.revision else "preview"
    (args.folder/(name+".json")).write_text(json.dumps(proof, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "reference", "verify"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--revision")
    for option in ("database", "reference", "bundle"):
        parser.add_argument("--"+option, type=Path)
    args = parser.parse_args()
    if args.action == "capture":
        capture(args.folder)
    else:
        (reference if args.action == "reference" else verify)(args, MarketCatalog.load(args.database))
