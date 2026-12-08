"""Measure bonus armor on last-slot drops before admitting any conversion."""

import argparse
import json
import math
import subprocess
from copy import copy, deepcopy
from pathlib import Path

from auctions import with_gear
from calibrate import SLOTS, Scorer, digest
from inventory import FOREVERSIMS, WOWSIMS
from market_jobs import demos, import_request
from market_stats import market_components
from native_armor import ARMOR, BONUS
from native_loot import catalog_data
from player_gear import PlayerGear
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog, Variant
from verify_bonus_armor import read_stats
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import candidates, check_state, prepared


def domain(catalog):
    routes = candidates(catalog)
    chosen = {}
    copies = []
    for ident, sources in routes.items():
        item = deepcopy(catalog.items[ident])
        stats = item["scalingOptions"]["0"].get("stats", {})
        if str(BONUS) not in stats or item.get("itemEffects") or item.get("setId"):
            continue
        amount = stats.pop(str(BONUS))
        require(type(amount) is int and amount > 0, "Invalid armor")
        stats[str(ARMOR)] = stats.get(str(ARMOR), 0) + amount
        chosen[ident] = sources
        copies.append(item)
    converted = copy(catalog)
    converted.items = catalog.items | {item["id"]: item for item in copies}
    return chosen, converted


def primary(proc, fight, spec, catalog, ident, slot, amount):
    index = list(SLOTS).index(slot)
    trial = import_request(deepcopy(demos()[spec]))
    trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][index] = {
        "id": ident
    }
    actual = PlayerGear(trial, catalog)
    require(actual.valid(actual.original), "Illegal primary placement")
    full = read_stats(proc, trial)
    minus = read_stats(proc, perturb(trial, BONUS, -amount, index))
    ordinary = read_stats(proc, perturb(trial, ARMOR, -amount, index))
    require(full[BONUS] > minus[BONUS], "Inactive stat probe")
    require(trial["encounter"]["duration"] == 120, "Different duration")
    trial["simOptions"] = {
        "iterations": 750,
        "randomSeed": "3241701",
        "useLabeledRands": True,
    }
    scores = fight.score(trial)
    removed_bonus = fight.score(perturb(trial, BONUS, -amount, index))
    removed_base = fight.score(perturb(trial, ARMOR, -amount, index))
    require(
        min(scores) > 0 and min(removed_bonus) > 0 and min(removed_base) > 0,
        "Invalid reference sample",
    )
    return {
        "fullScores": digest(scores),
        "minusBonusScores": digest(removed_bonus),
        "minusOrdinaryScores": digest(removed_base),
        "field": full[BONUS] - minus[BONUS],
        "bonus": full[ARMOR] - minus[ARMOR],
        "ordinary": full[ARMOR] - ordinary[ARMOR],
    }


def verify(database, bundle, control, reference, combat, reports):
    require(
        (combat / "WOWSIMS-REVISION").read_text().strip() == WOWSIMS,
        "Wrong combat reference",
    )
    for directory in (control, bundle):
        require(
            (directory / "FOREVERSIMS-REVISION").read_text().strip() == FOREVERSIMS,
            "Wrong native revision",
        )
    require(
        (reference / "WOWSIMS-REVISION").read_text().strip() == WOWSIMS,
        "Wrong primary revision",
    )
    catalog = MarketCatalog.load(database)
    routes, converted = domain(catalog)
    print("Items", sorted(routes), flush=True)
    require(
        set(routes) == {6447, 11631, 11805, 18353, 18376, 273297, 274160, 274432},
        "Recheck armor domain",
    )
    rows = []
    with (
        Reference(combat / "score") as fight,
        subprocess.Popen(
            [reference / "stats"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as proc,
    ):
        for spec, (engine, profile, original, player) in controls(bundle, catalog):
            if spec.endswith("-orc-control"):
                continue
            group = list(prepared(engine, original, player, converted, routes))
            if not group:
                continue
            by_id = {i: row for i, _, row in group}
            profile.update(iterations=750, seed=3241701, duration=120)
            with (
                catalog_data(bundle, engine, set(by_id), list(by_id.values())) as data,
                neutral_data(data, {r["id"] for r in by_id.values()}) as zero,
                Scorer(bundle, data) as direct,
                Scorer(bundle, zero) as probe,
                Scorer(control, data) as diagnostic,
            ):
                for ident, slot, record in group:
                    raw = catalog.raw_stats(Variant(ident))
                    amount = raw.pop(BONUS)
                    stats = market_components(raw, engine)
                    stats["armor"] = stats.get("armor", 0) + amount
                    require(stats == record["stats"], "Translated stats do not match")
                    measured = primary(proc, fight, spec, catalog, ident, slot, amount)
                    row = {
                        "spec": spec,
                        "id": ident,
                        "slot": slot,
                        "amount": amount,
                        "row": digest(record),
                        **measured,
                    }
                    rows.append(row)
                    if (
                        not math.isclose(
                            measured["ordinary"],
                            measured["bonus"],
                            rel_tol=0,
                            abs_tol=1e-8,
                        )
                        or measured["bonus"] <= 0
                        or measured["minusBonusScores"]
                        != measured["minusOrdinaryScores"]
                    ):
                        row["refused"] = "different armor contributions"
                    else:
                        gear = original | {slot: record["id"]}
                        equipped = with_gear(engine, profile, gear)
                        key = slot if engine == "paladin" else SLOTS[slot]
                        actual = direct.score(engine, equipped)
                        observed = diagnostic.score(engine, equipped)
                        check_state(
                            engine,
                            gear,
                            slot,
                            record,
                            catalog.items[ident],
                            actual,
                            observed,
                        )
                        replay = probe.score(
                            engine, equipped, {"slot": key, "changes": stats}
                        )
                        no_bonus = direct.score(
                            engine,
                            equipped,
                            {"slot": key, "stat": "armor", "amount": -amount},
                        )
                        delta = actual["stats"]["armor"] - no_bonus["stats"]["armor"]
                        require(
                            len(actual["scores"]) == 750
                            and min(actual["scores"]) > 0
                            and actual == replay,
                            "Native scores changed",
                        )
                        require(
                            math.isclose(
                                delta, measured["bonus"], rel_tol=0, abs_tol=1e-8
                            ),
                            "Native bonus mismatch",
                        )
                        row.update(
                            nativeDelta=delta,
                            direct=digest(actual),
                            probe=digest(replay),
                            diagnostic=digest(observed),
                            without=digest(no_bonus),
                        )
                    print(spec, ident, slot, row.get("refused", "PASS"), flush=True)
        proc.stdin.close()
    require(proc.returncode == 0, "Incomplete primary audit")
    accepted = {r["id"] for r in rows if "direct" in r}
    require(
        len(rows) == 26
        and sum("direct" in r for r in rows) == 17
        and accepted == {6447, 11631, 11805, 18376, 273297, 274432},
        "Unexpected armor coverage",
    )
    require(
        set(routes) - {r["id"] for r in rows} == {18353, 274160},
        "Recheck unsupported items",
    )
    report = {
        "excluded": {18353: "hp5", 274160: "unverified ranged type"},
        "native": FOREVERSIMS,
        "reference": WOWSIMS,
        "catalog": CATALOG_SHA256,
        "seed": 3241701,
        "seconds": 120,
        "iterations": 750,
        "routes": routes,
        "rows": rows,
    }
    reports.mkdir(exist_ok=True, parents=True)
    (reports / "hand-armor.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        "COMPLETE",
        len(rows),
        sum("direct" in r for r in rows),
        digest(json.loads(json.dumps(report))),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for flag in ("database", "bundle", "control", "reference", "combat", "reports"):
        parser.add_argument("--" + flag, type=Path, required=True)
    verify(**vars(parser.parse_args()))
