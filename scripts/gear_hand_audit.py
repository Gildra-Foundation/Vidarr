"""Cross-check last-slot reports without invoking the simulator or the network."""

from decimal import Decimal, ROUND_HALF_UP, localcontext
import hashlib
import json
import math
import re
from pathlib import Path

PREVIOUS = "341b62ae407a4d4d815517901a785bf578651098"
PRE_CONDITIONAL = "3a995a9cf9a36f79c8a4772342eaef5f8319dfa1"
SCREENS = {(lang, w) for lang in ("ru", "en") for w in (390, 1440)}
ROOT = Path(__file__).parent
NAMES = {
    14: ("MainHand", "main_hand"),
    15: ("OffHand", "off_hand"),
    16: ("Ranged", "ranged"),
}
ORC = "warrior-fury-orc-control"
PROFILES = {
    "paladin-retribution": ("Retribution paladin", "Паладин, воздаяние"),
    "rogue-combat": ("Combat rogue", "Разбойник, бой"),
    "hunter-marksmanship": ("Marksmanship hunter", "Охотник, стрельба"),
    "mage-fire": ("Fire mage", "Маг, огонь"),
    "warrior-fury": ("Fury warrior", "Воин, неистовство"),
    ORC: ("Orc fury warrior", "Воин-орк, неистовство"),
}
FACTIONS = [
    ("RaceOrc", 15, [9401, 9403, 9404]),
    ("RaceHuman", 15, []),
    ("RaceOrc", 16, [9400, 9412]),
    ("RaceHuman", 16, [9412]),
]


def settings(proof):
    return (proof["iterations"], proof["seed"]) == (750, 3241701)


def rogue_placements():
    # The original placement table predates the five corrected rogue items.
    raw = (ROOT / "forever-auction/native-axes.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "720bd9fa3730b153136eed50e0b8cd5c6a9efc13dd61890704e10e1510295918":
        raise ValueError("Changed rogue placement evidence")
    return {
        (spec, item, slot): (record, result)
        for spec, item, slot, _, record, _, result in json.loads(raw)["rows"]
        if spec == "rogue-combat" and item in (1292, 5196, 6692, 18347, 270256)
    }


def reviewed(rows, table, loot, base, horde):
    name = "native-horde" if horde else "native-hands"
    if not (
        table == json.loads((ROOT / "forever-auction" / (name + ".json")).read_bytes())
        and table["native"] == rows["native"] == base["revision"]
        and table["catalog"] == rows["catalog"] == loot["catalog"] == base["catalog"]
        and rows["loot"] == base["loot"]
        and settings(rows)
        and rows["seconds"] == 120
    ):
        return False
    expected = set()
    side = "horde" if horde else "alliance"
    routes = {}
    for slug, zone in loot["sources"].items():
        for d in zone["drops"]:
            if base["excluded"].get(str(d["id"])) != "Weapon or ranged slot":
                continue
            if horde and "alliance" not in d.get("friendly", []):
                continue
            expected.add(d["id"])
            if side not in d.get("friendly", []):
                routes.setdefault(d["id"], []).append([slug, d["npcId"]])
    additions = {} if horde else rogue_placements()
    placements = table["placements"] + [[*key, record] for key, (record, _) in additions.items()]
    actual = []
    seen = set()
    for r in rows["rows"]:
        key = (r["spec"], r["id"], r["slot"])
        if (
            key in seen
            or (key in additions and (r["record"], r["direct"]) != additions[key])
            or key[0] not in table["controls"]
            or key[1] not in routes
            or key[2] not in {"main_hand", "off_hand", "ranged"}
            or r["routes"] != routes[key[1]]
            or not re.fullmatch("[0-9a-f]{64}", r["direct"])
            or r["direct"] != r["probe"]
            or r["observed"] != r["direct"]
        ):
            return False
        actual.append([*key, r["record"]])
        seen.add(key)
    approved = {r[1] for r in actual}
    if sorted(actual) != sorted(placements) or set(rows["excluded"]) != {
        str(i) for i in expected - approved
    }:
        return False
    if horde:
        return (
            expected == {9400, 9401, 9403, 9404}
            and rows["excluded"] == {"9404": "Additional item effects"}
            and not rows["rejected"]
            and set(table["controls"]) == {ORC}
            and table["controls"][ORC][1] == "Orc"
            and seen
            == {
                (ORC, 9400, "ranged"),
                (ORC, 9401, "main_hand"),
                (ORC, 9401, "off_hand"),
                (ORC, 9403, "off_hand"),
            }
        )
    refused = {
        ("druid-balance", i, "main_hand")
        for i in (5200, 9416, 10799, 18725, 273037, 274601)
    }
    reasons = {
        f"{spec}/{i}/{slot}": f"Item {i} cannot be equipped in {slot.replace('_', ' ').title()} by {spec.split('-')[0].title()}."
        for spec, i, slot in refused
    }
    return (
        len(expected) == 293
        and len(additions) == 9
        and len(seen) == 509
        and len(approved) == 119
        and not seen.intersection(refused)
        and rows["rejected"] == reasons
        and len(table["controls"]) == 9
        and all(
            info[1] in ("Night Elf", "Human", "Dwarf")
            for info in table["controls"].values()
        )
    )


def baseline_proof(report, table):
    if not (
        settings(report)
        and report["seconds"] == 120
        and report["revision"] == table["native"]
    ):
        return False
    need = {
        (s, k)
        for s, (_, _, gear) in table["controls"].items()
        for k in ("full", "main_hand", "off_hand", "ranged")
        if k == "full" or dict(gear).get(k)
    }
    if len(need) != 23:
        return False
    for r in report["rows"]:
        spec, slot = r["spec"], r["removed"]
        if (spec, slot) not in need:
            return False
        need.remove((spec, slot))
        engine, _, original = table["controls"][spec]
        gear = dict(original)
        if slot != "full":
            gear[slot] = 0
        if not (
            r["gear"] == gear
            and r["direct"] == r["observed"]
            and re.fullmatch("[a-f0-9]{64}", r["direct"])
        ):
            return False
        state = r["effective"]
        if engine == "paladin":
            if state != (
                {"main_hand": 17182, "min": 223, "max": 372}
                if slot == "full"
                else {"main_hand": 0, "min": 1, "max": 2}
            ):
                return False
        else:
            off = (
                gear.get("off_hand")
                if spec in ("rogue-combat", "warrior-fury")
                else None
            )
            if [state[k][0] for k in ("main_hand", "off_hand", "ranged")] != [
                gear.get("main_hand") or off or None,
                off or None,
                gear.get("ranged") or None,
            ]:
                return False
            if slot == "main_hand" and not off and state["main_hand"][1] != "Unarmed":
                return False
            if slot == "ranged" and state["ranged"][1] != "No ranged weapon":
                return False
    return not need


def equal_value(a, b):
    return (
        type(a) in (int, float)
        and type(b) in (int, float)
        and math.isfinite(a)
        and math.isfinite(b)
        and abs(a - b) < 1e-8
    )


def secondary(n, revision, spec, index, ident, empty):
    slot = NAMES[index][1]
    return (
        not n.get("unsupported")
        and settings(n)
        and n["duration"] == 120
        and n["engine"] == "ForeverSims"
        and n["revision"] == revision
        and n["preset"] == spec
        and n["changes"] == {slot: ident}
        and n["emptySlots"] == ([slot] if empty else [])
        and n["baseline"] > 0
        and n["dps"] > 0
        and all(
            type(n[k]) in (float, int) and math.isfinite(n[k])
            for k in ("standardError", "baseline", "dps", "gain")
        )
        and n["standardError"] >= 0
        and equal_value(n["dps"] - n["baseline"], n["gain"])
    )


def refused(n):
    return set(n) == {"unsupported"} and n["unsupported"] is True


def same_search(old, new, worker, engine, index, zone, count, previous=PREVIOUS):
    def primary(r):
        return {k: v for k, v in r.items() if k not in ("revision", "native", "rows")}

    w = new["bestDps"]
    return (
        old["revision"] == previous
        and worker != previous
        and new["revision"] == worker
        and primary(old) == primary(new)
        and new["engineRevision"] == engine
        and new["engine"] == "WoWSims Forever"
        and new["domainExhausted"] is True
        and new["source"] == "loot"
        and new["mode"] == "full"
        and new["slots"] == [index]
        and new["locations"] == [zone]
        and new["scored"] == count
        and new["simulationFights"] == 750 * count
        and new["foreignGuestHTTP"] == 404
        and w["purchases"] == w["lots"] == []
        and w["copper"] == new["budgetCopper"] == 0
        and equal_value(w["dps"] - new["baselineDps"], w["gain"])
    )


def comparison_line(native, ru):
    def fmt(value, delta=False):
        if not value:
            return "0"
        if delta and abs(value) < 0.01:
            # Small deltas use two significant digits in the browser.
            with localcontext() as ctx:
                ctx.prec = 2
                ctx.rounding = ROUND_HALF_UP
                rounded = (+Decimal.from_float(value)).normalize()
            if abs(value) < 0.00001:
                text = format(rounded, "E")
            else:
                text = format(rounded, "f")
        else:
            rounded = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            text = format(rounded, ",.2f").rstrip("0").rstrip(".")
        return text.replace(",", "\u00a0").replace(".", ",") if ru else text

    return (f"{fmt(native['baseline'])} → {fmt(native['dps'])} DPS · Δ "
            f"{fmt(native['gain'], True)} ± {fmt(native['standardError'], True)}")


def screens(run, boss_ru):
    rows = run["rows"]
    if len(rows) != 4 or {(r["lang"], r["width"]) for r in rows} != SCREENS:
        return False
    for r in rows:
        ru = r["lang"] == "ru"
        if r["errors"] or r["overflow"] != 0:
            return False
        if not run["bestDps"]["changes"]:
            if "profileLabel" in r or r["line"] != (
                "В проверенных сборках прирост DPS не подтверждён."
                if ru
                else "No confirmed DPS gain in the tested loadouts."
            ):
                return False
            continue
        boss = run["bestDps"]["changes"][0]["sources"][0]["boss"]
        if r["bosses"] != [boss_ru if ru else boss] or r["clipped"] is not False:
            return False
        n = run["native"]
        if refused(n):
            if "profileLabel" in r or r["line"] != (
                "На этом примере замену воспроизвести нельзя."
                if ru
                else "This preset cannot reproduce the swap."
            ):
                return False
        else:

            line = comparison_line(n, ru)
            name = PROFILES[n["preset"]][int(ru)]
            label = name + (" · 120 с · 750 боёв" if ru else " · 120 s · 750 fights")
            if r["line"] != line or r.get("profileLabel") != label:
                return False
    return True


def faction_replay(
    before, preview, engine, native, after=None, proof=None, worker=None
):
    if not (
        settings(preview)
        and preview["engine"] == engine
        and preview["revision"] == PREVIOUS
        and len(before) == len(preview["rows"]) == len(FACTIONS)
    ):
        return False
    if after is not None and (
        len(after) != 4 or proof != preview | {"revision": worker}
    ):
        return False
    for pos, (race, index, items) in enumerate(FACTIONS):
        old = before[pos]
        run = old if after is None else after[pos]
        row = preview["rows"][pos]
        if after is not None and not (
            same_search(old, run, worker, engine, index, "uldaman", len(items) + 1)
            and screens(run, "Бейлог")
        ):
            return False
        if not (
            old["revision"] == PREVIOUS
            and old["race"] == row["race"] == race
            and row["slot"] == index
            and old["spec"] == "warrior-fury"
            and old["engineRevision"] == engine
            and old["scored"] == len(items) + 1
            and old["slots"] == [index]
            and old["locations"] == ["uldaman"]
            and old["foreignGuestHTTP"] == 404
            and old["source"] == "loot"
            and old["mode"] == "full"
            and old["domainExhausted"] is True
            and old["simulationFights"] == 750 * old["scored"]
            and old["budgetCopper"] == 0
            and old["baselineDps"] > 0
            and equal_value(old["baselineDps"], row["baseline"])
            and [t["id"] for t in row["trials"]] == items
        ):
            return False
        for t in row["trials"]:
            if not (
                equal_value(t["dps"] - row["baseline"], t["gain"])
                and equal_value(t["error"], t["error"])
                and t["error"] >= 0
            ):
                return False
        best = max(
            (r for r in row["trials"] if r["gain"] > 1.96 * r["error"]),
            key=lambda r: r["dps"],
            default=None,
        )
        w = old["bestDps"]
        if row["best"] != best or w["lots"] or w["purchases"] or w["copper"]:
            return False
        if race == "RaceHuman":
            if (
                best
                or row["presetCheck"] is not None
                or "native" in old
                or "native" in run
                or w["changes"]
                or w["gain"] != 0
                or w["gainStandardError"] != 0
                or w["dps"] != old["baselineDps"]
            ):
                return False
            continue
        ident = 9401 if index == 15 else 9400
        (change,) = w["changes"]
        if not (
            best
            and best["id"] == ident
            and change["item"] == {"id": ident}
            and change["oldItem"] == {}
            and change["slot"] == NAMES[index][0]
            and change["acquisition"] == "loot"
            and [(s["location"], s["npcId"]) for s in change["sources"]]
            == [("uldaman", 6906)]
            and all(
                equal_value(w[a], best[b])
                for a, b in (
                    ("gain", "gain"),
                    ("gainStandardError", "error"),
                    ("dps", "dps"),
                )
            )
            and refused(old["native"])
            and secondary(row["presetCheck"], native, ORC, index, ident, True)
            and (after is None or run["native"] == row["presetCheck"])
        ):
            return False
    return True


def searches(
    before, after, primary, proof, worker, engine, native, table, conditional=None
):
    special = conditional is not None
    previous = PRE_CONDITIONAL if special else PREVIOUS
    cases = slot_cases(special)
    if not (
        len(cases)
        == len(before)
        == len(after)
        == len(primary["rows"])
        == len(proof["rows"])
        == (8 if special else 11)
        and settings(proof)
        and settings(primary)
        and primary["engine"] == proof["engine"] == engine
        and primary["revision"] == previous
        and proof["revision"] == worker
    ):
        return False
    for c, old, run, raw, row in zip(
        cases, before, after, primary["rows"], proof["rows"], strict=True
    ):
        spec, index, ident = c["spec"], c["index"], c["item"]
        slot = NAMES[index][1]
        w = run["bestDps"]
        if not (
            same_search(
                old, run, worker, engine, index, c["location"], c["scored"], previous
            )
            and refused(old["native"])
            and run["spec"] == row["spec"] == spec
            and row["goal"] == "bestDps"
            and row["changes"] == {str(index): {"id": ident}}
            and raw | {"presetCheck": run["native"]} == row
            and w["gain"] > 1.96 * w["gainStandardError"] >= 0
            and all(
                equal_value(a, b)
                for a, b in (
                    (run["baselineDps"], row["baseline"]),
                    (w["dps"], row["dps"]),
                    (w["gain"], row["gain"]),
                    (w["gainStandardError"], row["standardError"]),
                )
            )
            and screens(run, c["bossRu"])
        ):
            return False
        (change,) = w["changes"]
        if not (
            change["slot"] == NAMES[index][0]
            and change["item"] == {"id": ident}
            and change["acquisition"] == "loot"
            and change["oldItem"] == ({"id": c["old"]} if c["old"] else {})
            and [(s["location"], s["npcId"]) for s in change["sources"]]
            == [(c["location"], c["npc"])]
        ):
            return False
        if special:
            active = c["creature"] == "Humanoid"
            target = 6 if active else 3
            if (
                run["creature"] != c["creature"]
                or row["creature"] != c["creature"]
                or not target_display(run, target, active)
            ):
                return False
            registered = any(
                r[:4] == [spec, ident, slot, target] for r in conditional["placements"]
            )
        else:
            registered = any(r[:3] == [spec, ident, slot] for r in table["placements"])
        unsupported = not registered or (
            c["old"] is None
            and (
                slot == "main_hand"
                or (slot == "ranged" and spec == "hunter-marksmanship")
            )
        )
        if c["declined"] is not unsupported:
            return False
        if unsupported:
            if not refused(run["native"]) or not refused(row["presetCheck"]):
                return False
        else:
            empty = c["old"] is None or not dict(table["controls"][spec][2]).get(slot)
            if not secondary(run["native"], native, spec, index, ident, empty):
                return False
    return True


def slot_cases(special):
    name = "forever-creature-slots" if special else "forever-last-slots"
    return json.loads((ROOT / "fixtures" / (name + ".json")).read_bytes())


def target_display(run, target, active):
    n = run["native"]
    if refused(n):
        return all("bonus" not in r for r in run["rows"])
    if n.get("targetType") != target or n.get("bonusActive") is not active:
        return False
    for r in run["rows"]:
        if r["lang"] == "ru":
            expected = (
                "Гуманоид · Бонус предмета действует против этой цели"
                if active
                else "Дракон · Бонус предмета не действует против этой цели"
            )
        else:
            expected = (
                "Humanoid · Item bonus active against this target"
                if active
                else "Dragonkin · Item bonus inactive against this target"
            )
        if r.get("bonus") != expected:
            return False
    return True


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def conditional_controls(data, table, negative, engine, base):
    # Pin all 255 observed records, including samples, NPC routes and refusals.
    if not (
        digest(data)
        == "f58cfd0ebb8550cfcfec9b1a43cdb094cc7e2eea481ea4e380ad235ad5096666"
        and digest(table)
        == "b09e8d4cef5d4616a3218b410bfd1b04b3d1ade67c083226031eacbf75e4cafa"
        and digest(negative)
        == "3398e3194e1b2c0c540196a24e90248b3aa4d1b0009b0225e4b58d9f465fbfab"
        and table
        == json.loads(
            (ROOT / "forever-auction/native-creature-slots.json").read_bytes()
        )
        and data["native"] == table["native"] == base["revision"]
        and data["reference"] == table["reference"] == engine
        and data["catalog"] == table["catalog"] == base["catalog"]
        and settings(data)
        and len(data["excluded"]) == 14
        and len(negative) == 29
        and len(data["primary"]) == 85
        and len(data["secondary"]) == 170
        and len(table["items"]) == 17
        and len(data["accepted"]) == 155
        and len(data["refused"]) == 15
        and data["accepted"] == table["placements"]
    ):
        return False
    primary = {(r["spec"], r["id"], r["slot"]): r for r in data["primary"]}
    expected = {(*key, active) for key in primary for active in (False, True)}
    seen = set()
    accepted = []
    refused_rows = []
    for r in data["secondary"]:
        key = r["spec"], r["id"], r["slot"]
        p = primary[key]
        active = r["active"]
        if not (
            p["disabled"] == p["inactive"]
            and r["routes"] == p["routes"]
            and (p["active"] == p["restored"]) == (p["different"] == 0)
            and r["creature"] == p["creature" if active else "other"]
            and r["direct"] == r["probe"] == r["observed"]
        ):
            return False
        seen.add((*key, active))
        target = refused_rows if active and p["different"] else accepted
        target.append([*key, r["creature"], r["record"]])
    return (
        seen == expected
        and data["accepted"] == accepted
        and data["refused"] == refused_rows
    )


def conditional_searches(
    before, after, primary, proof, worker, engine, native, table, conditional, preview
):
    if not (
        digest(primary)
        == "dbf88a07e4c0997d167890651d468233997b17144cdda869930cb095c9f02d24"
        and digest(preview)
        == "ec487e393c539e437df22d0e85a02a33d53cd5b5c0372abbe33bbd17697f099f"
        and len(after) == len(preview) == 8
        and conditional
        == json.loads(
            (ROOT / "forever-auction/native-creature-slots.json").read_bytes()
        )
        and table
        == json.loads((ROOT / "forever-auction/native-hands.json").read_bytes())
    ):
        return False
    return preview == [
        {"state": case["state"], "native": r["native"]}
        for case, r in zip(slot_cases(True), after, strict=True)
    ] and searches(
        before, after, primary, proof, worker, engine, native, table, conditional
    )
