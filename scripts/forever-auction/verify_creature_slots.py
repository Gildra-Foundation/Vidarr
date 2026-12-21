"""Measure conditional dungeon drops in the final three equipment slots.

Keep the reference and native series separate. Only the exact recorded target
and slot can be considered for later review. This tool cannot enable runtime
support on its own.
"""

import argparse
import json
import math
import os
import re
from collections import Counter
from copy import copy, deepcopy
from pathlib import Path
from statistics import mean, stdev
from unittest.mock import patch

from auctions import EquipLimits, with_gear
from calibrate import SLOTS, Scorer, digest
from inventory import FOREVERSIMS, WOWSIMS
from loot_sources import locations
from market_jobs import demos, import_request
from market_stats import market_components
from native_hands import ALLOWED, translate
from native_loot import NATIVE_SLOTS, catalog_data, engine_id
from native_mobs import TYPES, targeted
from player_gear import Worn
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog, Variant
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import check_state
from verify_pair_effects import digest as score_digest


def stripped(catalog, ident, active):
    c = copy(catalog)
    c.items = dict(catalog.items)
    entry = c.items[ident] = deepcopy(catalog.items[ident])
    conditions = entry.pop("mobTypes")
    scaling = entry["scalingOptions"]["0"]
    (bonus,) = scaling.pop("mobTypeStats")
    require(bonus["mobTypes"] == conditions, "Incorrect target")
    if active:
        for k, v in bonus["stats"].items():
            scaling["stats"][k] = scaling["stats"].get(k, 0) + v
    return c


def domain(catalog, native):
    profiles = dict(controls(native, catalog))
    limits = EquipLimits(catalog.items)
    routes = {}
    for slug, zone in locations().items():
        for drop in zone["drops"]:
            i = drop["id"]
            item = catalog.items[i]
            if item["type"] in (13, 14) and set(item) - ALLOWED == {"mobTypes"}:
                require("alliance" not in drop.get("friendly", []), "Missing route")
                routes.setdefault(i, []).append([slug, drop["npcId"]])
    require(len(routes) == 18, "Wrong source count")
    for i, source in sorted(routes.items()):
        item = catalog.items[i]
        for spec, (engine, _profile, original, player) in profiles.items():
            if spec.endswith("-orc-control"):
                continue
            for index in player.eligible_slots(item):
                slot = NATIVE_SLOTS[index]
                gear = list(player.original)
                gear[index] = Worn(i)
                why = []
                if i in original.values():
                    why.append("already equipped")
                if not limits.valid(original | {slot: i}):
                    why.append("native gear")
                if not player.valid(gear):
                    why.append("primary gear")
                if (spec, item.get("weaponType")) in (
                    ("druid-balance", 6),
                    ("rogue-combat", 1),
                ):
                    why.append("class")
                try:
                    for active in (False, True):
                        translated = translate(
                            stripped(catalog, i, active), i, engine, i
                        )
                        if slot not in translated["equipSlots"]:
                            why.append("wrong slot")
                except ValueError as exc:
                    why.append(str(exc))
                yield spec, i, index, source, why


def measure_reference(bundle, native, database, report, ident):
    require(
        (bundle / "WOWSIMS-REVISION").read_text().strip() == WOWSIMS,
        "Different WoWSims",
    )
    catalog = MarketCatalog.load(database)
    choices = [r for r in domain(catalog, native) if r[1] == ident and not r[-1]]
    require(choices, "Missing eligible control")
    item = catalog.items[ident]
    (bonus,) = item["scalingOptions"]["0"]["mobTypeStats"]
    (creature,) = item["mobTypes"]
    other = 1 if creature == 3 else 3
    require(bonus["mobTypes"] == [creature], "Invalid creature channel")
    rows = []
    with (
        Reference(bundle / "score") as direct,
        patch.dict(os.environ, WOWSIMS_CONTROL_ITEM=str(ident)),
        Reference(bundle / "score-no-mob") as off,
    ):
        for spec, _, index, routes, _ in choices:
            slot = NATIVE_SLOTS[index]
            p = import_request(deepcopy(demos()[spec]))
            p["simOptions"] = {
                "iterations": 750,
                "randomSeed": "3241701",
                "useLabeledRands": True,
            }
            gear = p["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            old = gear[index]
            gear[index] = {"id": ident}
            require(
                sum(g.get("id") == ident for g in gear) == 1, "Multiple control copies"
            )
            (target,) = p["encounter"]["targets"]
            require(target["mobType"] == "MobTypeDragonkin", "Unexpected target")
            target["mobType"] = "MobType" + TYPES[other]
            inactive, disabled = direct.score(p), off.score(p)
            require(inactive == disabled, "Inactive effect changed fights")
            target["mobType"] = "MobType" + TYPES[creature]
            active, removed = direct.score(p), off.score(p)
            restored = p
            for field, value in bonus["stats"].items():
                restored = perturb(restored, int(field), value)
            raw = off.score(restored)
            require(
                all(
                    len(s) == 750 and all(math.isfinite(x) and x > 0 for x in s)
                    for s in (inactive, disabled, active, removed, raw)
                ),
                "Invalid samples",
            )
            diff = [x - y for x, y in zip(active, removed, strict=True)]
            rows.append(
                {
                    "id": ident,
                    "slot": slot,
                    "spec": spec,
                    "routes": routes,
                    "creature": creature,
                    "other": other,
                    "old": old,
                    "bonus": bonus["stats"],
                    "inactive": score_digest(inactive),
                    "disabled": score_digest(disabled),
                    "active": score_digest(active),
                    "removed": score_digest(removed),
                    "restored": score_digest(raw),
                    "gain": mean(diff),
                    "error": stdev(diff) / math.sqrt(len(diff)),
                    "different": sum(x != y for x, y in zip(active, raw, strict=True)),
                }
            )
            print(ident, spec, slot, mean(diff), rows[-1]["different"], flush=True)
    report.write_text(
        json.dumps(
            {
                "reference": WOWSIMS,
                "catalog": CATALOG_SHA256,
                "iterations": 750,
                "seed": 3241701,
                "rows": rows,
            },
            indent=2,
        )
        + "\n"
    )


def probe_increments(extra, engine):
    if set(extra) == {"14", "15"} and extra["14"] == extra["15"]:
        increment = {"attackPower": extra["14"]}
        if engine == "paladin":
            increment["rangedAttackPower"] = extra["15"]
    elif set(extra) == {"5"}:
        increment = {"spellPower": extra["5"]}
        if engine == "spec":
            increment["spellDamageOnly"] = extra["5"]
    else:
        raise ValueError("Unexpected conditional stat vector")
    return increment


def measure_native(bundle, control, database, report, spec):
    for binary in (bundle, control):
        require(
            (binary / "FOREVERSIMS-REVISION").read_text().strip() == FOREVERSIMS,
            "Engine differs",
        )
    catalog = MarketCatalog.load(database)
    engine, profile, original, _player = dict(controls(bundle, catalog))[spec]
    profile.update(seed=3241701, duration=120, iterations=750)
    choices = [r for r in domain(catalog, bundle) if r[0] == spec and not r[-1]]
    require(
        choices
        and not any(catalog.items[i].get("mobTypes") for i in original.values() if i),
        "Baseline has a conditional item",
    )
    rows = []
    for active in (False, True):
        by_id = {}
        for _, i, _, _, _ in choices:
            item = catalog.items[i]
            (bonus,) = item["scalingOptions"]["0"]["mobTypeStats"]
            record = translate(
                stripped(catalog, i, active), i, engine, engine_id(engine, i)
            )
            expected = market_components(catalog.raw_stats(Variant(i)), engine)
            if active:
                for k, v in probe_increments(bonus["stats"], engine).items():
                    expected[k] = expected.get(k, 0) + v
            expected = {k: v for k, v in expected.items() if v}
            require(record["stats"] == expected, "Different stats")
            by_id[i] = record
        with (
            catalog_data(bundle, engine, set(by_id), list(by_id.values())) as data,
            neutral_data(data, {r["id"] for r in by_id.values()}) as neutral,
            Scorer(bundle, data) as direct,
            Scorer(bundle, neutral) as probe,
            Scorer(control, data) as inspect,
        ):
            for _, i, index, routes, _ in choices:
                item = catalog.items[i]
                slot = NATIVE_SLOTS[index]
                (creature,) = item["mobTypes"]
                target = creature if active else 1 if creature == 3 else 3
                r = by_id[i]
                gear = original | {slot: r["id"]}
                state = with_gear(engine, targeted(profile, engine, target), gear)
                actual = direct.score(engine, state)
                observed = inspect.score(engine, state)
                check_state(engine, gear, slot, r, item, actual, observed)
                stats = r["stats"]
                change = (
                    {
                        "slot": slot if engine == "paladin" else SLOTS[slot],
                        "changes": stats,
                    }
                    if stats
                    else None
                )
                replay = probe.score(engine, state, change)
                require(
                    len(actual["scores"]) == 750
                    and actual == replay
                    and all(math.isfinite(x) and x > 0 for x in actual["scores"]),
                    "Native stat probe differs",
                )
                rows.append(
                    {
                        "spec": spec,
                        "id": i,
                        "slot": slot,
                        "creature": target,
                        "active": active,
                        "record": digest(r),
                        "routes": routes,
                        "stats": stats,
                        "dps": mean(actual["scores"]),
                        "direct": digest(actual),
                        "probe": digest(replay),
                        "observed": digest(observed),
                    }
                )
                print(spec, i, slot, target, rows[-1]["dps"], flush=True)
    report.write_text(
        json.dumps(
            {
                "native": FOREVERSIMS,
                "catalog": CATALOG_SHA256,
                "iterations": 750,
                "seed": 3241701,
                "seconds": 120,
                "rows": rows,
            },
            indent=2,
        )
        + "\n"
    )


def plan(database, bundle):
    catalog = MarketCatalog.load(database)
    rows = list(domain(catalog, bundle))
    allowed = [r for r in rows if not r[-1]]
    items = sorted({r[1] for r in allowed})
    specs = sorted({r[0] for r in allowed})
    require(
        len(rows) == 99 and len(allowed) == 85 and len(items) == 17 and len(specs) == 9,
        "Review changed conditional domain",
    )
    return items, specs, rows


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def read_series(path, kind, revision):
    r = json.loads(path.read_bytes())
    require(
        r[kind] == revision
        and r["catalog"] == CATALOG_SHA256
        and type(r["iterations"]) is int
        and r["iterations"] == 750
        and type(r["seed"]) is int
        and r["seed"] == 3241701
        and (kind == "reference" or r["seconds"] == 120),
        "Different combat settings",
    )
    require(
        isinstance(r["rows"], list)
        and r["rows"]
        and all(
            type(row["id"]) is int and type(row["creature"]) is int for row in r["rows"]
        ),
        "Invalid series",
    )
    return r["rows"]


def verify_reference(r, item, slot, index, source):
    spec = r["spec"]
    base = import_request(demos()[spec])["raid"]["parties"][0]["players"][0][
        "equipment"
    ]["items"][index]
    (bonus,) = item["scalingOptions"]["0"]["mobTypeStats"]
    (target,) = item["mobTypes"]
    require(
        r["slot"] == slot
        and r["routes"] == source
        and r["old"] == base
        and r["bonus"] == bonus["stats"]
        and r["creature"] == target
        and r["other"] == (1 if target == 3 else 3)
        and all(
            re.fullmatch("[a-f0-9]{64}", r[k])
            for k in ("active", "inactive", "disabled", "removed", "restored")
        )
        and r["inactive"] == r["disabled"]
        and type(r["different"]) is int
        and 0 <= r["different"] <= 750
        and (r["active"] == r["restored"]) == (r["different"] == 0)
        and finite(r["gain"])
        and finite(r["error"])
        and 0 <= r["error"] < math.inf
        and ((r["active"] == r["removed"]) == (r["gain"] == r["error"] == 0)),
        "Incorrect primary samples or route",
    )


def verify_native(r, catalog, engine, source):
    ident = r["id"]
    (creature,) = catalog.items[ident]["mobTypes"]
    active = r["active"]
    require(
        type(active) is bool
        and r["creature"] == (creature if active else 1 if creature == 3 else 3),
        "Wrong target",
    )
    record = translate(
        stripped(catalog, ident, active), ident, engine, engine_id(engine, ident)
    )
    require(
        r["slot"] in record["equipSlots"]
        and r["routes"] == source
        and r["record"] == digest(record)
        and r["stats"] == record["stats"]
        and r["direct"] == r["observed"] == r["probe"]
        and re.fullmatch("[a-f0-9]{64}", r["direct"])
        and finite(r["dps"])
        and r["dps"] > 0,
        "Incorrect native report",
    )


def review(database, bundle, reports):
    items, specs, domain = plan(database, bundle)
    require(
        set(reports.glob("ref-*.json")) == {reports / f"ref-{i}.json" for i in items}
        and set(reports.glob("native-*.json"))
        == {reports / f"native-{s}.json" for s in specs},
        "Missing or unexpected series",
    )
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle, catalog))
    expected = {
        (s, i, NATIVE_SLOTS[k]): (k, routes)
        for s, i, k, routes, reasons in domain
        if not reasons
    }
    refs = {}
    native = {}
    for i in items:
        for r in read_series(reports / f"ref-{i}.json", "reference", WOWSIMS):
            key = r["spec"], r["id"], r["slot"]
            require(
                r["id"] == i and key in expected and key not in refs,
                "Duplicate or unknown placement",
            )
            index, source = expected[key]
            verify_reference(r, catalog.items[i], key[2], index, source)
            refs[key] = r
    for s in specs:
        for r in read_series(reports / f"native-{s}.json", "native", FOREVERSIMS):
            key = r["spec"], r["id"], r["slot"]
            which = (*key, r["active"])
            require(
                key in expected and r["spec"] == s and which not in native,
                "Unknown or duplicate native row",
            )
            verify_native(r, catalog, profiles[s][0], expected[key][1])
            native[which] = r
    require(
        len(refs) == len(expected) == 85 and len(native) == 170, "Incomplete coverage"
    )
    accepted = []
    refused = []
    for key in sorted(refs):
        for active in (False, True):
            row = native[(*key, active)]
            dest = refused if active and refs[key]["different"] else accepted
            dest.append([*key, row["creature"], row["record"]])
    saved = {
        "reference": WOWSIMS,
        "native": FOREVERSIMS,
        "catalog": CATALOG_SHA256,
        "iterations": 750,
        "seed": 3241701,
        "accepted": accepted,
        "refused": refused,
        "excluded": [[s, i, NATIVE_SLOTS[k], why] for s, i, k, _, why in domain if why],
        "primary": [refs[key] for key in sorted(refs)],
        "secondary": [native[key] for key in sorted(native)],
    }
    print(
        len(accepted),
        "accepted",
        len(refused),
        "refused",
        Counter(r[0] for r in refused),
    )
    (reports / "conditional-slots.json").write_text(json.dumps(saved, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("list", "reference", "native", "review"))
    parser.add_argument("--reports", required=True, type=Path)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--control", type=Path)
    parser.add_argument("--item", type=int)
    parser.add_argument("--spec")
    args = parser.parse_args()
    items, specs, rows = plan(args.database, args.bundle)
    if args.item is not None and (args.step != "reference" or args.item not in items):
        parser.error("Choose an eligible item for the reference step")
    if args.spec is not None and (args.step != "native" or args.spec not in specs):
        parser.error("Choose an eligible specialization for the native step")
    args.reports.mkdir(parents=True, exist_ok=True)
    if args.step == "list":
        print(items, specs, Counter(tuple(r[-1]) for r in rows))
    elif args.step == "reference":
        if not args.reference:
            parser.error("--reference is required")
        for i in [args.item] if args.item else items:
            measure_reference(
                args.reference,
                args.bundle,
                args.database,
                args.reports / f"ref-{i}.json",
                i,
            )
    elif args.step == "native":
        if not args.control:
            parser.error("--control is required")
        for spec in [args.spec] if args.spec else specs:
            measure_native(
                args.bundle,
                args.control,
                args.database,
                args.reports / f"native-{spec}.json",
                spec,
            )
    else:
        review(args.database, args.bundle, args.reports)
