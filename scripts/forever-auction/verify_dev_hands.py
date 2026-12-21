"""Reproduce the last-slot DEV searches against WoWSims and ForeverSims."""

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
from player_gear import SLOTS, PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import FIELDS, check, preset, require, run

CASES = json.loads(
    (Path(__file__).parents[1] / "fixtures/forever-last-slots.json").read_bytes()
)


def series(conditional):
    if conditional:
        path = Path(__file__).parents[1] / "fixtures/forever-creature-slots.json"
        return "forever-creature-slots", json.loads(path.read_bytes())
    return "forever-hands", CASES


def request(case):
    profile = control(case["spec"], case["index"])
    slots = profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    if case["old"]:
        slots[case["index"]] = {"id": case["old"]}
    if case["other"]:
        slots[14] = {"id": case["other"]}
    if "creature" in case:
        profile["encounter"]["targets"][0]["mobType"] = "MobType" + case["creature"]
    return profile


def native_result(native, case, player, w):
    spec, index, zone = case["spec"], case["index"], case["location"]
    conditional = "creature" in case
    book = Buyouts([])
    add_drops(book, [zone], player.faction)
    try:
        result = compare(
            native,
            spec,
            player,
            book,
            w["changes"],
            winner=w,
            budget=0,
            slots=[index],
            verify=True,
        )
    except ValueError as exc:
        expected = (
            "Unverified native placement"
            if spec == "druid-balance"
            else "Unverified empty native baseline"
        )
        if conditional:
            expected = "Unverified creature placement"
        if not case["declined"] or str(exc) != expected:
            raise
        result = {"unsupported": True}
    else:
        require(not case["declined"], "Unexpected secondary estimate")
        if conditional:
            active = case["creature"] == "Humanoid"
            require(
                result["targetType"] == (6 if active else 3)
                and result["bonusActive"] is active,
                "Wrong creature bonus",
            )
    return result


def preview(reports, database, native, conditional):
    require(conditional, "Preview requires --conditional")
    prefix, cases = series(True)
    before = json.loads((reports / f"{prefix}-before.json").read_bytes())
    catalog = MarketCatalog.load(database)
    results = []
    for case, row in zip(cases, before, strict=True):
        player = PlayerGear(import_request(request(case)), catalog)
        result = native_result(native, case, player, row["bestDps"])
        results.append({"state": case["state"], "native": result})
    (reports / f"{prefix}-preview.json").write_text(json.dumps(results, indent=2) + "\n")


def capture(reports, conditional=False):
    prefix, cases = series(conditional)
    rows = []
    for case in cases:
        job = run(
            {
                "profile": request(case),
                "source": "loot",
                "mode": "full",
                "locations": [case["location"]],
                "slots": [case["index"]],
            }
        )
        check(job["bestDps"], job)
        require(job["native"] == {"unsupported": True}, "Expected previous release")
        row = dict(
            spec=case["spec"], foreignGuestHTTP=404, **{k: job[k] for k in FIELDS}
        )
        if conditional:
            row["creature"] = case["creature"]
        rows.append(row)
    (reports / f"{prefix}-before.json").write_text(json.dumps(rows, indent=2) + "\n")


def replay(reports, reference, native, database, primary_only, conditional=False):
    prefix, cases = series(conditional)
    catalog = MarketCatalog.load(database)
    before = json.loads((reports / f"{prefix}-before.json").read_bytes())
    after = (
        before
        if primary_only
        else json.loads((reports / f"{prefix}-dev.json").read_bytes())
    )
    verified = []

    def primary(r):
        return {k: v for k, v in r.items() if k not in ("revision", "native", "rows")}

    with Reference(reference / "score") as engine:
        for case, old, row in zip(cases, before, after, strict=True):
            spec, index, zone, ident = (
                case["spec"],
                case["index"],
                case["location"],
                case["item"],
            )
            require(
                primary(old) == primary(row)
                and (primary_only or old["revision"] != row["revision"]),
                "Primary results changed",
            )
            require(
                row["spec"] == spec
                and row["engineRevision"] == WOWSIMS
                and row["source"] == "loot"
                and row["mode"] == "full"
                and row["slots"] == [index]
                and row["locations"] == [zone]
                and row["budgetCopper"] == 0
                and row["domainExhausted"]
                and row["scored"] == case["scored"],
                "Different search",
            )
            w = row["bestDps"]
            check(w, row)
            (change,) = w["changes"]
            require(
                change["slot"] == SLOTS[index]
                and change["oldItem"] == ({"id": case["old"]} if case["old"] else {})
                and change["item"] == {"id": ident}
                and change["acquisition"] == "loot"
                and [(s["location"], s["npcId"]) for s in change["sources"]]
                == [(zone, case["npc"])]
                and not w["purchases"],
                "Different drop",
            )
            p = import_request(request(case))
            player = PlayerGear(p, catalog)
            p["simOptions"] = {
                "iterations": 750,
                "randomSeed": "3241701",
                "useLabeledRands": True,
            }
            trial = deepcopy(p)
            trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {
                "id": ident
            }
            a, b = engine.score(p), engine.score(trial)
            delta = [y - x for x, y in zip(a, b, strict=True)]
            values = [
                statistics.mean(a),
                statistics.mean(b),
                statistics.mean(delta),
                statistics.stdev(delta) / math.sqrt(len(delta)),
            ]
            actual = [row["baselineDps"], w["dps"], w["gain"], w["gainStandardError"]]
            require(
                len(delta) == 750
                and all(
                    math.isclose(x, y, abs_tol=1e-8, rel_tol=0)
                    for x, y in zip(values, actual, strict=True)
                ),
                "Different WoWSims samples",
            )
            record = {
                "spec": spec,
                "goal": "bestDps",
                "changes": {str(index): change["item"]},
                "baseline": values[0],
                "dps": values[1],
                "gain": values[2],
                "standardError": values[3],
            }
            if conditional:
                require(row["creature"] == case["creature"], "Wrong creature")
                record["creature"] = case["creature"]
            if not primary_only:
                result = native_result(native, case, player, w)
                if not case["declined"]:
                    preset(row, spec, "bestDps", "native")
                require(
                    json.loads(json.dumps(result)) == row["native"],
                    "Different native simulation",
                )
                record["presetCheck"] = result
            verified.append(record)
            print(case["state"], ident, values[2], flush=True)
    proof = {
        "engine": WOWSIMS,
        "revision": after[0]["revision"],
        "iterations": 750,
        "seed": 3241701,
        "rows": verified,
    }
    name = f"{prefix}-primary.json" if primary_only else f"{prefix}-replay.json"
    (reports / name).write_text(json.dumps(proof, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True)
    parser.add_argument("--conditional", action="store_true")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("before")
    cmd = sub.add_parser("preview")
    for flag in ("native", "database"):
        cmd.add_argument("--" + flag, type=Path, required=True)
    cmd = sub.add_parser("replay")
    cmd.add_argument("--primary-only", action="store_true")
    for flag in ("reference", "native", "database"):
        cmd.add_argument("--" + flag, type=Path, required=True)
    args = vars(parser.parse_args())
    {"before": capture, "preview": preview, "replay": replay}[args.pop("action")](**args)
