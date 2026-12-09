"""Audit explicitly equipped Forever dungeon items against the native engine."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import SLOTS, Scorer, digest
from inventory import FOREVERSIMS
from loot_catalog import VERIFIED
from loot_sources import locations
from native_hands import translate
from native_loot import NATIVE_SLOTS, catalog_data, engine_id
from variants import CATALOG_SHA256, MarketCatalog
from verify_native_drops import controls, neutral_data

ITERATIONS = 750


def check_slot_build(bundle, control):
    def revisions(folder):
        return {p.name: p.read_text().strip() for p in folder.glob("*-REVISION")}

    direct = revisions(bundle)
    if direct.get("FOREVERSIMS-REVISION") != FOREVERSIMS or direct != revisions(control):
        raise ValueError("Slot diagnostic must match the native engine and all its patches")


def candidates(catalog, horde_only=False):
    routes = defaultdict(list)
    for slug, zone in locations().items():
        for d in zone["drops"]:
            if catalog.items[d["id"]]["type"] in (13, 14):
                routes[d["id"]].append(
                    [slug, d["npcId"], "alliance" not in d.get("friendly", [])]
                )
    if len(routes) != 293:
        raise ValueError("Dungeon catalog changed")
    if horde_only:
        restricted = {
            i for i, sources in routes.items() if not any(r[2] for r in sources)
        }
        if restricted != {9400, 9401, 9403, 9404}:
            raise ValueError("Recheck faction-specific drops")
        routes = defaultdict(list)
        for slug, zone in locations().items():
            for d in zone["drops"]:
                if d["id"] in restricted and "horde" not in d.get("friendly", []):
                    routes[d["id"]].append([slug, d["npcId"], True])
        if set(routes) != restricted:
            raise ValueError("Missing Horde route")
    return routes


def prepared(engine, original, player, catalog, routes):
    limits = EquipLimits(catalog.items)
    for ident, sources in sorted(routes.items()):
        if ident in original.values() or not any(r[2] for r in sources):
            continue
        try:
            row = translate(catalog, ident, engine, engine_id(engine, ident))
        except ValueError:
            continue
        for index in player.eligible_slots(catalog.items[ident]):
            slot = NATIVE_SLOTS[index]
            if slot in row["equipSlots"] and limits.valid(original | {slot: ident}):
                yield ident, slot, row


def check_state(engine, gear, slot, record, item, actual, observed):
    state = observed.pop("placement")
    if observed != actual:
        raise ValueError("Instrumented scores or stats changed")
    if engine == "paladin":
        if state != gear or slot != "main_hand":
            raise ValueError("Different paladin loadout")
        stats = actual["stats"]
        effective = [stats[k] for k in ("weapon_min", "weapon_max", "weapon_speed")]
        if stats["weapon_hands"] != record["slot"]:
            raise ValueError("Different paladin slot")
    else:
        if state["ids"] != [i for i in gear.values() if i]:
            raise ValueError("Unexpected equipment")
        equipped = state[slot]
        if record["subclass"] in (None, "Shield"):
            if (
                state["shield"] != (record["subclass"] == "Shield")
                or state["dualWield"]
                or equipped.get("id")
            ):
                raise ValueError("Incorrect off-hand state")
            return
        if (
            equipped["id"] != gear[slot]
            or equipped["subclass"] != record["subclass"]
            or equipped["slot"] != record["slot"]
        ):
            raise ValueError("Native item replaced or moved")
        if slot == "main_hand" and state["twoHand"] != (item["handType"] == 4):
            raise ValueError("Unexpected hand requirement")
        if slot == "off_hand" and not state["dualWield"]:
            raise ValueError("Inactive second hand")
        effective = [
            equipped[k] for k in ("weaponDamageMin", "weaponDamageMax", "weaponSpeed")
        ]
    scaling = item["scalingOptions"]["0"]
    if effective != [
        scaling["weaponDamageMin"],
        scaling["weaponDamageMax"],
        item["weaponSpeed"],
    ]:
        raise ValueError("Different native range or timing")


def verify(database, bundle, control, report, horde_only=False):
    check_slot_build(bundle, control)
    catalog = MarketCatalog.load(database)
    routes = candidates(catalog, horde_only)
    rows = []
    rejected = {}
    for spec, (engine, profile, original, player) in controls(bundle, catalog):
        if spec.endswith("-orc-control") != horde_only:
            continue
        if horde_only and (
            profile["race"] != "Orc"
            or player.faction != 2
            or any(
                catalog.items[i].get("factionRestriction", 0) not in (0, 2)
                for i in original.values()
                if i
            )
        ):
            raise ValueError("Incompatible Horde profile")
        group = list(prepared(engine, original, player, catalog, routes))
        ids = {i for i, _, _ in group}
        by_id = {i: r for i, _, r in group}
        print(spec, len(group), flush=True)
        if not ids:
            continue
        profile.update(seed=3241701, duration=120, iterations=ITERATIONS)
        with (
            catalog_data(bundle, engine, ids, list(by_id.values())) as data,
            neutral_data(data, {r["id"] for r in by_id.values()}) as neutral,
            Scorer(bundle, data) as direct,
            Scorer(bundle, neutral) as probe,
            Scorer(control, data) as inspect,
        ):
            for i, slot, r in group:
                gear = original | {slot: r["id"]}
                equipped = with_gear(engine, profile, gear)
                try:
                    actual = direct.score(engine, equipped)
                    observed = inspect.score(engine, equipped)
                    check_state(
                        engine, gear, slot, r, catalog.items[i], actual, observed
                    )
                    stats = r["stats"]
                    bonus = (
                        {
                            "slot": slot if engine == "paladin" else SLOTS[slot],
                            "changes": stats,
                        }
                        if stats
                        else None
                    )
                    replay = probe.score(engine, equipped, bonus)
                    if (
                        len(actual["scores"]) != ITERATIONS
                        or actual != replay
                        or not all(n > 0 for n in actual["scores"])
                    ):
                        raise ValueError("Direct and stat probe differ")
                except ValueError as exc:
                    rejected[f"{spec}/{i}/{slot}"] = str(exc)
                    print("REJECT", spec, i, slot, exc, flush=True)
                    continue
                rows.append(
                    {
                        "spec": spec,
                        "id": i,
                        "slot": slot,
                        "record": digest(r),
                        "routes": [s[:2] for s in routes[i] if s[2]],
                        "direct": digest(actual),
                        "probe": digest(replay),
                        "observed": digest(observed),
                    }
                )
        print("checked", len(rows), flush=True)
    exclusions = {}
    for ident in set(routes) - {r["id"] for r in rows}:
        try:
            translate(catalog, ident, "spec", ident)
            exclusions[ident] = "No verified native placement"
        except ValueError as exc:
            exclusions[ident] = str(exc)
    out = {
        "native": FOREVERSIMS,
        "catalog": CATALOG_SHA256,
        "loot": hashlib.sha256(VERIFIED.read_bytes()).hexdigest(),
        "iterations": ITERATIONS,
        "seconds": 120,
        "seed": 3241701,
        "rows": rows,
        "rejected": rejected,
        "excluded": exclusions,
    }
    report.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print(
        "placements",
        len(rows),
        "items",
        len(routes) - len(exclusions),
        Counter(exclusions.values()),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "control", "report"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--horde-only", action="store_true")
    verify(**vars(parser.parse_args()))
