"""Recompute every legal option in five single-slot searches on the public mage."""

import argparse
import json
import math
import statistics
from copy import deepcopy
from pathlib import Path

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import demos, import_request
from picker_effects import OUTPUT
from player_gear import SLOTS, PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import check, require
from verify_drop_equipment import candidates

CASES = (
    ("new", 2, None, "shadowfang-keep", 3748, "next"),
    ("old", 1, 273457, "scholomance", 13960, "old"),
    ("both", 0, 273645, "gnomeregan", 9492, "both"),
    ("outside", 1, 6723, "scholomance", 13960, "old"),
    ("clean", 1, None, "scholomance", 13960, None),
)


def close(x, y):
    return math.isclose(x, y, rel_tol=0, abs_tol=1e-8)


def replay(catalog, engine, slot, old, zone):
    profile = deepcopy(demos()["mage-fire"])
    profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][slot] = (
        {"id": old} if old else {}
    )
    p = import_request(profile)
    p["simOptions"] = {
        "iterations": 750,
        "randomSeed": "3241701",
        "useLabeledRands": True,
    }
    player = PlayerGear(p, catalog)
    book = Buyouts([])
    add_drops(book, [zone], player.faction)
    base = player.fight(engine, player.original)
    require(len(base) == 750, "Incomplete control")
    trials = []
    for ident, index, gear, sources in candidates(player, book):
        if index != slot:
            continue
        scores = player.fight(engine, gear)
        delta = [y - x for x, y in zip(base, scores, strict=True)]
        trials.append(
            {
                "item": ident,
                "dps": statistics.mean(scores),
                "gain": statistics.mean(delta),
                "error": statistics.stdev(delta) / math.sqrt(len(delta)),
                "bosses": sorted(s["npcId"] for s in sources),
            }
        )
    return {"baseline": statistics.mean(base), "trials": trials}


def screens(reports, phase, rows):
    expected = {}
    saved = 0
    for name, _, _, _, _, scope in CASES:
        if phase == "before":
            scope = None
        saved += int(scope is not None)
        for lang in ("ru", "en"):
            for width in (390, 1440):
                expected[name, lang, width] = (scope, saved)
    for row in rows:
        key = (row["name"], row["lang"], row["width"])
        require(key in expected, "Unexpected or duplicate screen")
        scope, count = expected.pop(key)
        require(
            row["scope"] == scope
            and row["saved"] == count
            and row["errors"] == []
            and row["overflow"] == 0,
            "Invalid screen",
        )
        wording = {
            "ru": {"next": "новой вещи", "old": "надетой вещи", "both": "обеих вещей"},
            "en": {"next": "new item", "old": "equipped item", "both": "both items"},
        }
        if scope:
            require(
                wording[key[1]][scope] in row["text"] and "DPS" in row["text"],
                "Wrong notice",
            )
        else:
            require(row["text"] is None, "Unexpected notice")
        name, lang, width = key
        for suffix in ("", "-compare") if name == "clean" else ("",):
            png = (reports / f"{phase}-{name}-{lang}-{width}{suffix}.png").read_bytes()
            require(
                png.startswith(b"\x89PNG\r\n\x1a\n")
                and 0 < int.from_bytes(png[16:20], "big") <= width,
                "Missing or clipped screenshot",
            )
    require(not expected, "Missing screen")


def shoulders(catalog, winner, native):
    expected = json.loads((Path(__file__).resolve().parents[1] /
                           "fixtures/forever-effect-shoulders.json").read_bytes())
    if native is not None:
        from native_loot import compare
        profile = deepcopy(demos()["mage-fire"])
        player = profile["raid"]["parties"][0]["players"][0]
        player.update(profession1="Engineering", profession2="Tailoring")
        player["equipment"]["items"][2] = {}
        control = PlayerGear(import_request(profile), catalog)
        book = Buyouts([])
        add_drops(book, ["shadowfang-keep"], control.faction)
        result = compare(native, "mage-fire", control, book, winner["changes"],
                         verify=True, winner=winner, budget=0, slots=[2])
        require(result == expected, "Different native comparison for item 3748")
    return expected


def verify(database, bundle, reports, before_only, worker=None, native=None):
    catalog = MarketCatalog.load(database)
    require(
        (bundle / "WOWSIMS-REVISION").read_text().strip() == WOWSIMS, "Wrong engine"
    )
    unverified = set(json.loads(OUTPUT.read_bytes())["unverified"])
    before = json.loads((reports / "before.json").read_bytes())
    screens(reports, "before", before["shots"])
    proof = []
    with Reference(bundle / "score") as engine:
        for case, row in zip(CASES, before["runs"], strict=True):
            name, slot, old, zone, target, scope = case
            data = row["data"]
            require(
                row["name"] == name
                and row["guestHTTP"] == 404
                and data["slots"] == [slot]
                and data["engineRevision"] == WOWSIMS
                and data["locations"] == [zone]
                and data["source"] == "loot"
                and data["mode"] == "full"
                and data["budgetCopper"] == 0
                and data["domainExhausted"] is True,
                "Wrong control",
            )
            w = data["bestDps"]
            check(w, data)
            (swap,) = w["changes"]
            require(
                swap["slot"] == SLOTS[slot]
                and swap["oldItem"] == ({"id": old} if old else {})
                and swap["item"] == {"id": target}
                and swap["acquisition"] == "loot"
                and not w["purchases"]
                and not w["lots"],
                "Wrong swap",
            )
            require(
                (old in unverified, target in unverified)
                == (scope in ("old", "both"), scope in ("next", "both")),
                "Wrong effect attribution",
            )
            test = replay(catalog, engine, slot, old, zone)
            count = len(test["trials"]) + 1
            require(
                count == data["scored"] and 750 * count == data["simulationFights"],
                "Incomplete search",
            )
            win = max(
                (r for r in test["trials"] if r["gain"] > 1.96 * r["error"]),
                key=lambda r: r["dps"],
            )
            require(
                target == win["item"]
                and sorted(s["npcId"] for s in swap["sources"]) == win["bosses"]
                and close(w["dps"], win["dps"])
                and close(w["gain"], win["gain"])
                and close(w["gainStandardError"], win["error"])
                and close(test["baseline"], data["baselineDps"]),
                "Wrong result",
            )
            proof.append({"name": name, **test})
            print("PASS", name, count, win["gain"], flush=True)
    if not before_only:
        after = json.loads((reports / "after.json").read_bytes())
        screens(reports, "after", after["shots"])
        if worker is not None:
            require(
                len(worker) == 40 and all(c in "0123456789abcdef" for c in worker),
                "Wrong release",
            )
            for row in before["runs"]:
                row["data"]["revision"] = worker
            first = before["runs"][0]["data"]
            require(first["native"] == {"unsupported": True}, "Unexpected old shoulder control")
            first["native"] = shoulders(catalog, first["bestDps"], native)
        require(before["runs"] == after["runs"], "Search changed after deployment")
        require(
            json.loads((reports / "replay.json").read_bytes()) == proof,
            "Replay changed",
        )
    else:
        (reports / "replay.json").write_text(json.dumps(proof, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("database", "bundle", "reports"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--before-only", action="store_true")
    parser.add_argument("--worker")
    parser.add_argument("--native", type=Path)
    verify(**vars(parser.parse_args()))
