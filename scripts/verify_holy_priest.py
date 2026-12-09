"""Recompute the anonymized Holy priest search and deterministic talent controls."""

import argparse
import json
import math
from fractions import Fraction as Q
from itertools import product
from pathlib import Path

from verify_healer_timing import factors, read, replay
from verify_holy_spells import BUILD, ENGINE, EXPECTED

ACTIVE = [2050, 393870, 1246517, 1247166, 1250562, 1250565]
ALL = sorted(ACTIVE + [596, 1247131])
PROFILES = Path(__file__).resolve().parents[1] / "apps/web/tests/farm-upgrades/healer-profiles.json"


def book(ids):
    spells = []
    if 2050 in ids:
        serenity = dict(id=2050, cost=Q("2.375"), cast=0, cd=60, direct=Q("21.4493"), urgent=True)
        if 1246517 in ids:
            serenity.update(direct=Q("23.59423"), splash=Q("3.53914"))
        if 1250562 in ids:
            serenity["critBonus"] = Q("0.1")
        spells.append(serenity)
    spells.append(dict(id=17, cost=Q("3.1"), cast=0, direct=0, shield=Q("4.638"), cd=Q("7.5")))
    if 596 in ids:
        spells.append(dict(id=596, cost=Q("3.69495" if 1247131 in ids else "4.347"),
                           cast=Q("2.5"), direct=Q("5.78742"), group=True))
    spells.append(dict(id=2061, cost=Q("2.2185" if 1247166 in ids else "2.61"),
                       cast=Q("1.5"), direct=Q("7.843" if 393870 in ids else "6.82"), urgent=True))
    spells.append(dict(id=2060, cost=Q("2.28"), cast=Q("2.5"), direct=Q("9.72861")))
    return spells


def check(ok, where):
    if not ok:
        raise ValueError(f"Unverified Holy priest evidence: {where}")


def compare(actual, ids, params, group, label, echo=None):
    expected = replay(book(ids), params, group, ids, echo)
    check(actual.keys() == expected.keys(), label)
    for k, v in expected.items():
        value = actual[k]
        if k in ("holyTalents", "casts"):
            check(v == value and all(type(n) is int for n in (value.values() if k == "casts" else value)), (label, k))
        else:
            check(type(value) in (float, int) and math.isfinite(value) and abs(v - value) < 1e-6, (label, k))
    return expected["hps"]


def verified(inputs, grid, dbc):
    try:
        check(dbc == dict(build=BUILD, engine=ENGINE, spells=EXPECTED), "spell data")
        verify(inputs, grid)
    except (ValueError, KeyError, TypeError, ArithmeticError, IndexError, AssertionError):
        return False
    return True


def verify(inputs, grid):
    profile, = [p for p in read(PROFILES) if p["spec"] == 257]
    check(inputs["talents"] == ACTIVE and len(inputs["rows"]) == len(profile["options"]) == 11, "inputs")
    current = "mastery" in inputs
    if current:
        from verify_holy_echo import verify_search
        verify_search(inputs)
    for option, row in zip(profile["options"], inputs["rows"], strict=True):
        check((row["item"], row["slot"], row["old"], row["delta"]) ==
              (option["item"], option["slot"], option["old"], option["delta"]), "swap")
        m = row["model"]
        check(m["spell"] == 2061, "direct spell")
        direct = []
        for delta in ({}, option["delta"]):
            power, haste, crit, vers = factors(profile["stats"], delta)
            direct.append(float(power * Q("6.82") * (1 + crit) * (1 + vers) / max(Q(".75"), Q("1.5") / haste)))
        for key, value in zip(("before", "after", "percent"), [*direct, 100 * (direct[1] / direct[0] - 1)]):
            check(type(m[key]) in (int, float) and abs(m[key] - value) < 1e-6, key)
        trials = m["trials"]
        changes = []
        for party, pair in zip((False, True), trials, strict=True):
            base, swap = [compare(pair[key], ACTIVE, factors(profile["stats"], delta), party, (row["item"], party, key))
                          for key, delta in (("base", {}), ("swap", option["delta"]))]
            changes.append(swap - base)
        single, group = changes
        result = ("both" if group < -1e-6 else "single") if single < -1e-6 else (
            "party" if group < -1e-6 else "gain" if max(changes) > 1e-6 else "flat")
        if current:
            check(row["decision"]["baseline"] == result, "baseline result")
            eligible = row["decision"]["eligible"]
        else:
            check("echo" not in m and "decision" not in row and "change" not in row, "missing mastery")
            eligible = result == "gain"
        check(row["result"] == result and row["eligible"] is eligible, "route")
    controls = product([[], [2050], [596], [596, 2050], [596, 2050, 1246517], ACTIVE, ALL],
                       [50, 75, 100, 105, 113, 125, 150, 200, 250, 500], [0, 25, 95, 100], [False, True])
    for n, (r, (ids, haste, crit, party)) in enumerate(zip(grid, controls, strict=True)):
        check(r["stats"] == dict(power=2400, vers=.08, haste=haste / 100, crit=crit / 100)
              and r["group"] is party, n)
        compare(r["trial"], ids, (2400, Q(haste, 100), Q(crit, 100), Q(8, 100)), party, n)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    inputs, grid, dbc = [json.loads((folder / f"holy-{key}.json").read_bytes())
                         for key in ("comparisons", "grid", "dbc")]
    if not verified(inputs, grid, dbc):
        raise SystemExit("Unverified priest search, control grid or spell data")
    print("PASS", 88 if "mastery" in inputs else 44, "search trials, 560 controls, 11 routing decisions")
