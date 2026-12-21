"""Replay all Uldaman options for two factions with otherwise equal slots."""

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
from native_hand_controls import ORC
from native_loot import compare
from player_gear import SLOTS, PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, preset, require, run

SPEC = "warrior-fury"
CASES = {
    ("RaceOrc", 15): [9401, 9403, 9404],
    ("RaceHuman", 15): [],
    ("RaceOrc", 16): [9400, 9412],
    ("RaceHuman", 16): [9412],
}


def profile(race, slot):
    p = control(SPEC, slot)
    p["raid"]["parties"][0]["players"][0]["race"] = race
    return p


def capture(reports, before):
    rows = []
    for race, index in CASES:
        job = run(
            {
                "profile": profile(race, index),
                "source": "loot",
                "mode": "full",
                "locations": ["uldaman"],
                "slots": [index],
            }
        )
        rows.append(
            dict(
                spec=SPEC,
                race=race,
                foreignGuestHTTP=404,
                **{k: job[k] for k in FIELDS if k in job},
            )
        )
        print(race, index, job["scored"], job["bestDps"]["gain"], flush=True)
    name = "forever-uldaman-before.json" if before else "forever-uldaman-dev.json"
    (reports / name).write_text(json.dumps(rows, indent=2) + "\n")


def replay(reports, database, reference, native, preview):
    catalog = MarketCatalog.load(database)
    before = json.loads((reports / "forever-uldaman-before.json").read_bytes())
    searches = (
        before
        if preview
        else json.loads((reports / "forever-uldaman-dev.json").read_bytes())
    )

    def primary(r):
        return {k: v for k, v in r.items() if k not in ("revision", "native", "rows")}

    verified = []
    with Reference(reference / "score") as engine:
        for (race, index), old, job in zip(CASES, before, searches, strict=True):
            require(
                old["revision"] == "341b62ae407a4d4d815517901a785bf578651098"
                and (preview or job["revision"] != old["revision"])
                and primary(old) == primary(job),
                "Primary result changed",
            )
            p = import_request(profile(race, index))
            player = PlayerGear(p, catalog)
            require(player.faction == (2 if race == "RaceOrc" else 1), "Wrong faction")
            book = Buyouts([])
            add_drops(book, ["uldaman"], player.faction)
            items = sorted(
                v.base
                for v in book.drops
                if index in player.eligible_slots(catalog.items[v.base])
            )
            require(items == CASES[race, index], "Wrong dungeon options")
            require(
                job["engineRevision"] == WOWSIMS
                and job["engine"] == "WoWSims Forever"
                and job["spec"] == SPEC
                and job["race"] == race
                and job["locations"] == ["uldaman"]
                and job["slots"] == [index]
                and job["mode"] == "full"
                and job["source"] == "loot"
                and job["budgetCopper"] == 0
                and job["domainExhausted"]
                and job["scored"] == len(items) + 1
                and job["simulationFights"] == 750 * job["scored"]
                and job["foreignGuestHTTP"] == 404,
                "Different search scope or access",
            )
            p["simOptions"] = {
                "iterations": 750,
                "randomSeed": "3241701",
                "useLabeledRands": True,
            }
            a = engine.score(p)
            base = statistics.mean(a)
            require(abs(base - job["baselineDps"]) < 1e-8, "Different primary baseline")
            trials = []
            for ident in items:
                trial = deepcopy(p)
                trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][
                    index
                ] = {"id": ident}
                b = engine.score(trial)
                delta = [y - x for x, y in zip(a, b, strict=True)]
                trials.append(
                    {
                        "id": ident,
                        "dps": statistics.mean(b),
                        "gain": statistics.mean(delta),
                        "error": statistics.stdev(delta) / math.sqrt(len(delta)),
                    }
                )
            best = max(
                (r for r in trials if r["gain"] > 1.96 * r["error"]),
                key=lambda r: r["dps"],
                default=None,
            )
            w = job["bestDps"]
            require(
                w["lots"] == w["purchases"] == [] and w["copper"] == 0,
                "Unexpected price",
            )
            result = None
            if race == "RaceOrc":
                check(w, job)
                (change,) = w["changes"]
                require(
                    old.get("native") == {"unsupported": True}
                    and best
                    and best["id"] == (9401 if index == 15 else 9400)
                    and change["slot"] == SLOTS[index]
                    and change["oldItem"] == {}
                    and change["item"] == {"id": best["id"]}
                    and change["acquisition"] == "loot"
                    and [(s["location"], s["npcId"]) for s in change["sources"]]
                    == [("uldaman", 6906)]
                    and all(
                        abs(w[k] - best[v]) < 1e-8
                        for k, v in [
                            ("dps", "dps"),
                            ("gain", "gain"),
                            ("gainStandardError", "error"),
                        ]
                    ),
                    "Wrong winner or source",
                )
                result = compare(
                    native,
                    SPEC,
                    player,
                    book,
                    w["changes"],
                    winner=w,
                    budget=0,
                    slots=[index],
                    verify=True,
                )
                preset(job | {"native": result}, ORC, "bestDps", "native")
                if not preview:
                    require(
                        json.loads(json.dumps(result)) == job["native"],
                        "Different secondary result",
                    )
            else:
                require(
                    best is None
                    and not w["changes"]
                    and w["gain"] == w["gainStandardError"] == 0
                    and w["dps"] == job["baselineDps"]
                    and "native" not in job,
                    "Incorrect Alliance upgrade",
                )
            verified.append(
                {
                    "race": race,
                    "slot": index,
                    "baseline": base,
                    "trials": trials,
                    "best": best,
                    "presetCheck": result,
                }
            )
            print(
                race, index, len(items), result["gain"] if result else None, flush=True
            )
    name = "forever-uldaman-preview.json" if preview else "forever-uldaman-replay.json"
    data = {
        "revision": searches[0]["revision"],
        "engine": WOWSIMS,
        "iterations": 750,
        "seed": 3241701,
        "rows": verified,
    }
    if not preview:
        prior = json.loads((reports / "forever-uldaman-preview.json").read_bytes())
        require(
            prior["revision"] == before[0]["revision"]
            and prior | {"revision": data["revision"]} == json.loads(json.dumps(data)),
            "Independent preview and released controls differ",
        )
    (reports / name).write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("before", "dev"):
        sub.add_parser(name)
    cmd = sub.add_parser("replay")
    for flag in ("reference", "native", "database"):
        cmd.add_argument("--" + flag, type=Path, required=True)
    cmd.add_argument("--preview", action="store_true")
    args = vars(parser.parse_args())
    action = args.pop("action")
    if action == "replay":
        replay(**args)
    else:
        capture(args["reports"], action == "before")
