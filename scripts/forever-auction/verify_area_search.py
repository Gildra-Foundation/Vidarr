"""Measure eight isolated/paired DEV searches, and replay both engines offline."""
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
from set_effects import membership, simulate, summarize
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, preset, require, run

CASES = (
    ("mage-fire", 9, "ruins-of-lordaeron", 271214, (8, 271207)),
    ("warrior-fury", 0, "kroldok-stronghold", 275006, (4, 275005)),
    ("rogue-combat", 2, "alcaz-prison", 276741, (4, 287020)),
    ("paladin-retribution", 4, "kroldok-stronghold", 275005, None),
    ("mage-fire", 8, "ruins-of-lordaeron", 271207, None),
)


def cases():
    for spec, slot, zone, item, companion in CASES:
        for paired in ([False, True] if companion else [False]):
            profile = control(spec, slot)
            if paired:
                gear = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                gear[companion[0]] = {"id": companion[1]}
            yield str(item) + ("-pair" if paired else ""), spec, dict(
                profile=profile, source="loot", mode="full", locations=[zone], slots=[slot])


def capture(out, before):
    for key, spec, request in cases():
        job = run(request)
        fields = FIELDS if before else (*FIELDS, "setEffects")
        row = {k: job[k] for k in fields if k in job}
        (out / (key+".json")).write_text(json.dumps(row, indent=2) + "\n")
        print(key, spec, job["scored"], job["bestDps"]["gain"], flush=True)


def verify(before, out, database, reference, native, live):
    require((reference/"WOWSIMS-REVISION").read_text().strip() == WOWSIMS, "Unexpected WoWSims")
    catalog = MarketCatalog.load(database)
    rows = []
    with Reference(reference/"score") as engine:
        for key, spec, request in cases():
            previous = json.loads((before/(key+".json")).read_bytes())
            ident = int(key.split("-")[0])
            index, = request["slots"]
            paired = key.endswith("-pair")
            w = previous["bestDps"]
            check(w, previous)
            change, = w["changes"]
            require(previous["engineRevision"] == WOWSIMS and previous["native"] == {"unsupported": True}
                    and previous["source"] == "loot" and previous["mode"] == "full"
                    and previous["locations"] == request["locations"] and previous["slots"] == [index]
                    and previous["scored"] == 2 and previous["simulationFights"] == 1500
                    and previous["domainExhausted"] and change["item"] == {"id": ident}
                    and change["oldItem"] == {} and change["slot"] == SLOTS[index]
                    and change["acquisition"] == "loot" and not w["lots"], "Unexpected DEV control")
            profile = import_request(request["profile"])
            profile["simOptions"] = dict(iterations=750, randomSeed="3241701", useLabeledRands=True)
            trial = deepcopy(profile)
            trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {"id": ident}
            player, equipped = (PlayerGear(p, catalog) for p in (profile, trial))
            require(player.valid(player.original) and equipped.valid(equipped.original), "Illegal equipment")
            left, right = engine.score(profile), engine.score(trial)
            delta = [y-x for x, y in zip(left, right, strict=True)]
            expected = [mean(left), mean(right), mean(delta), stdev(delta)/math.sqrt(len(delta))]
            actual = [previous["baselineDps"], w["dps"], w["gain"], w["gainStandardError"]]
            require(len(delta) == 750 and all(abs(x-y) < 1e-8 for x, y in zip(expected, actual, strict=True)),
                    "Primary fight samples differ")
            control_set = simulate(reference, profile, player.original, equipped.original)
            effect = summarize(control_set, left, right, membership(catalog, player.original),
                               membership(catalog, equipped.original))
            require(bool(effect) == paired, "Unverified bonus threshold")
            if paired:
                bonus, = effect["gained"]
                require(not effect["lost"] and bonus["id"] == catalog.items[ident]["setId"]
                        and bonus["count"] == 2, "Unexpected two-piece effect")
            book = Buyouts([])
            add_drops(book, request["locations"], player.faction)
            try:
                result = compare(native, spec, player, book, w["changes"], winner=w, slots=[index], verify=True)
            except ValueError as exc:
                require(paired and str(exc) == "Set bonus cannot be excluded", str(exc))
                result = {"unsupported": True}
            else:
                require(not paired, "Active set treated as a passive piece")
            if live:
                job = json.loads((out/(key+".json")).read_bytes())
                require(job["revision"] != previous["revision"] and job.get("setEffects", {}).get("bestDps") == effect,
                        "Wrong release or set effect")
                require({k: job[k] for k in FIELDS} == previous | {
                    "revision": job["revision"], "native": json.loads(json.dumps(result))},
                    "Different search or native replay")
                if not paired:
                    preset(job, spec, "bestDps", "native")
            rows.append(dict(case=key, spec=spec, gain=mean(delta), effect=effect, native=result))
            print(key, mean(delta), result.get("gain", "set"), flush=True)
    (out/"replay.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--capture", choices=["before", "after"])
    parser.add_argument("--live", action="store_true")
    for flag in ("before", "database", "reference", "native"):
        parser.add_argument("--"+flag, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.capture:
        capture(args.out, args.capture == "before")
    else:
        verify(args.before, args.out, args.database, args.reference, args.native, args.live)
