"""Reissue eight DEV searches. Require unchanged WoWSims results and an exact new native replay."""
import argparse
import json
from pathlib import Path

from auctions import Buyouts
from loot_sources import add_drops
from market_jobs import import_request
from native_loot import compare
from player_gear import PlayerGear
from variants import MarketCatalog
from verify_dev_gear import FIELDS, check, preset, require, run
from verify_utility_search import cases


def searches():
    yield from cases(True)
    yield next(row for row in cases() if row[0] == "belt")


def capture(folder):
    for name, _, _, _, request in searches():
        job = run(request)
        row = {k: job[k] for k in FIELDS if k in job}
        (folder / (name + ".json")).write_text(json.dumps(row, indent=2) + "\n")
        print(name, job["bestDps"]["gain"], job.get("native", {}).get("gain"), flush=True)


def verify(args):
    catalog = MarketCatalog.load(args.database)
    result = []
    for name, spec, ident, npc, request in searches():
        filename = name + ".json"
        before = json.loads((args.before / filename).read_bytes())
        after = json.loads((args.after / filename).read_bytes())
        def primary(job):
            return {k: v for k, v in job.items() if k not in ("revision", "native")}

        require(before["revision"] != after["revision"] and after["revision"] == args.revision
                and primary(before) == primary(after)
                and before["slots"] == request["slots"] and before["locations"] == request["locations"]
                and before["domainExhausted"] and before["simulationFights"] == 1500 and before["scored"] == 2,
                "Primary search changed")
        winner = after["bestDps"]
        if name == "gloves":
            require(not winner["changes"] and not winner["gain"] and "native" not in before
                    and "native" not in after, "Spurious upgrade")
        else:
            check(winner, after)
            change, = winner["changes"]
            require(change["item"] == {"id": ident} and [s["npcId"] for s in change["sources"]] == [npc],
                    "Wrong source")
            if name == "duration":
                require("native" not in before and "native" not in after, "Unverified encounter")
            else:
                player = PlayerGear(import_request(request["profile"]), catalog)
                book = Buyouts([])
                add_drops(book, request["locations"], player.faction)
                direct = compare(args.bundle, spec, player, book, winner["changes"],
                                 winner=winner, slots=request["slots"], verify=True)
                for job in (before, after):
                    preset(job, spec, "bestDps", "native")
                require(after["native"] == json.loads(json.dumps(direct))
                        and (before["native"] == after["native"]) == (name == "spirit"),
                        "Native replay or scope changed")
        result.append(dict(case=name, spec=spec, candidate=ident, gain=winner["gain"],
                           previous=before.get("native", {}).get("gain"), current=after.get("native", {}).get("gain")))
        print(name, "PASS", flush=True)
    (args.after / "replay.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("after", type=Path)
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--revision")
    for key in ("before", "database", "bundle"):
        parser.add_argument("--" + key, type=Path)
    args = parser.parse_args()
    args.after.mkdir(parents=True, exist_ok=True)
    if args.capture:
        capture(args.after)
    else:
        verify(args)
