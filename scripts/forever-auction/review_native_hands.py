"""Reconcile native slot evidence with the pinned catalogs and every attempted placement."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from calibrate import digest
from inventory import FOREVERSIMS
from loot_catalog import VERIFIED
from native_hands import require_baseline, translate
from variants import CATALOG_SHA256, MarketCatalog
from verify_native_drops import controls
from verify_native_hands import candidates, prepared


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_baselines(data, profiles):
    require(
        data["revision"] == FOREVERSIMS
        and data["iterations"] == 750
        and data["seed"] == 3241701
        and data["seconds"] == 120,
        "Different baseline controls",
    )
    expected = set()
    for spec, (_, _, gear, _) in profiles.items():
        if spec.endswith("-orc-control"):
            continue
        expected.add((spec, "full"))
        expected.update(
            (spec, k) for k in ("main_hand", "off_hand", "ranged") if gear.get(k)
        )
    observed = set()
    unsafe = set()
    for r in data["rows"]:
        spec, removed = r["spec"], r["removed"]
        require(
            (spec, removed) in expected and (spec, removed) not in observed,
            "Unexpected baseline",
        )
        observed.add((spec, removed))
        engine, _, original, _ = profiles[spec]
        gear = original if removed == "full" else original | {removed: 0}
        require(
            gear == r["gear"]
            and re.fullmatch("[0-9a-f]{64}", r["direct"])
            and r["direct"] == r["observed"],
            "Changed baseline",
        )
        state = r["effective"]
        if engine == "paladin":
            require(
                state
                == (
                    {"main_hand": 17182, "min": 223, "max": 372}
                    if removed == "full"
                    else {"main_hand": 0, "min": 1, "max": 2}
                ),
                "Paladin effective range changed",
            )
        else:
            dual = spec in ("rogue-combat", "warrior-fury")
            off = gear.get("off_hand") if dual else None
            expected_main = gear.get("main_hand") or off or None
            require(
                state["main_hand"][0] == expected_main
                and state["off_hand"][0] == (off or None)
                and state["ranged"][0] == (gear.get("ranged") or None),
                "Native fallback changed",
            )
            if expected_main is None:
                require(
                    state["main_hand"][1] == "Unarmed", "Expected synthetic main-hand"
                )
            if removed == "ranged":
                require(
                    state["ranged"][1] == "No ranged weapon",
                    "Expected synthetic ranged slot",
                )
        try:
            require_baseline(spec, gear)
        except ValueError:
            unsafe.add((spec, removed))
    require(
        observed == expected
        and len(observed) == 23
        and unsafe == {k for k in expected if k[1] in ("main_hand", "ranged")},
        "Unsafe baseline acceptance",
    )
    return len(unsafe)


def review(report, catalog, profiles, horde):
    require(
        report["native"] == FOREVERSIMS
        and report["catalog"] == CATALOG_SHA256
        and report["loot"] == hashlib.sha256(VERIFIED.read_bytes()).hexdigest()
        and (report["seed"], report["iterations"], report["seconds"])
        == (3241701, 750, 120),
        "Different combat inputs",
    )
    routes = candidates(catalog, horde)
    expected = {}
    for spec, (engine, _, original, player) in profiles.items():
        if spec.endswith("-orc-control") != horde:
            continue
        for ident, slot, row in prepared(engine, original, player, catalog, routes):
            expected[spec, ident, slot] = digest(row)
    approved = []
    blocked = {}
    # Native class rules disallow these categories despite primary eligibility.
    for key in list(expected):
        spec, i, slot = key
        if (spec, catalog.items[i].get("weaponType")) not in (
            ("druid-balance", 6),
            ("rogue-combat", 1),
        ):
            continue
        title = slot.replace("_", " ").title()
        cls = spec.split("-")[0].title()
        blocked[f"{spec}/{i}/{slot}"] = (
            f"Item {i} cannot be equipped in {title} by {cls}."
        )
        expected.pop(key)
    require(report["rejected"] == blocked, "Unreviewed class or slot refusal")
    for r in report["rows"]:
        key = (r["spec"], r["id"], r["slot"])
        require(
            key in expected and expected.pop(key) == r["record"],
            "Unreviewed or duplicate placement",
        )
        require(
            r["routes"] == [route[:2] for route in routes[r["id"]] if route[2]],
            "Changed faction or source",
        )
        require(
            re.fullmatch("[0-9a-f]{64}", r["direct"])
            and r["direct"] == r["probe"] == r["observed"],
            "Inconsistent native controls",
        )
        approved.append([*key, r["record"]])
    items = {r[1] for r in approved}
    require(
        not expected
        and (len(approved), len(items), len(blocked))
        == ((4, 3, 0) if horde else (500, 119, 15)),
        "Missing placements",
    )
    excluded = {}
    for ident in routes.keys() - items:
        try:
            translate(catalog, ident, "spec", ident)
        except ValueError as exc:
            excluded[str(ident)] = str(exc)
        else:
            excluded[str(ident)] = "No verified native placement"
    require(report["excluded"] == excluded, "Incorrect exclusion or reason")
    if horde:
        require(
            report["excluded"] == {"9404": "Additional item effects"},
            "Horde exception changed",
        )
    return sorted(approved)


def export_table(profiles, placements, output):
    # Include the exact initial equipment. Its iteration order determines the
    # native simulator's gear array, including paired slots.
    bindings = {
        name: [engine, p["race"], list(gear.items())]
        for name, (engine, p, gear, _) in profiles.items()
        if any(r[0] == name for r in placements)
    }
    table = {
        "native": FOREVERSIMS,
        "catalog": CATALOG_SHA256,
        "controls": bindings,
        "placements": placements,
    }
    output.write_text(json.dumps(table, separators=(",", ":")) + "\n")
    print("Reviewed", len(placements), digest(table))


def verify(database, bundle, reports, output, horde_output=None):
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle, catalog))

    def read(name):
        return json.loads((reports / f"forever-{name}.json").read_bytes())

    print("Blocked baselines", validate_baselines(read("baselines"), profiles))
    orc = review(read("hands-orc"), catalog, profiles, True)
    print("Horde controls", len(orc))
    if horde_output:
        export_table(profiles, orc, horde_output)
    if output is None:
        return
    placements = review(read("hands"), catalog, profiles, False)
    export_table(profiles, placements, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "reports"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument(
        "--output",
        type=Path,
        help="Also review all Alliance controls and export their placements",
    )
    parser.add_argument(
        "--horde-output",
        type=Path,
        help="Export restricted Horde placements separately",
    )
    verify(**vars(parser.parse_args()))
