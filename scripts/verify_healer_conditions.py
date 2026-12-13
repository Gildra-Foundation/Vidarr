"""Recompute the six non-Holy healer searches with an independent event queue."""
import argparse
import json
import math
from fractions import Fraction as Q
from itertools import product
from pathlib import Path

from gear_healing_audit import checksum
from verify_healer_mastery import SPELLS
from verify_healer_timing import factors, rate, read, replay
from verify_holy_echo import outcome
from verify_holy_priest import PROFILES

CASES = {65: ("halfLight", "fullLight"), 105: ("firstHot", "allHots"), 256: ("grace",),
         264: ("deep",), 270: ("gust",), 1468: ("halfLife", "fullLife")}


def check(ok, label):
    if not ok:
        raise ValueError(f"Unverified healer scenario: {label}")


def compare(actual, expected, label):
    if isinstance(expected, dict):
        check(isinstance(actual, dict) and actual.keys() == expected.keys(), label)
        for key in expected:
            compare(actual[key], expected[key], (*label, key))
    elif isinstance(expected, float):
        check(type(actual) in (float, int) and math.isfinite(actual) and abs(actual - expected) < 1e-6, label)
    else:
        check(type(actual) is type(expected) and actual == expected, label)


def scenarios(inputs, delta):
    m, spec = inputs["mastery"], inputs["spec"]
    base, rating = m["value"], m["rating_normalized"]
    coeff = Q(SPELLS[spec][1])
    old = rate(Q(rating, 46))
    check(abs(m["rating_bonus"] - old * coeff) < Q(1, 1000), spec)
    new = base + (rate(Q(rating+delta, 46)) - old) * coeff
    return [[(key, value/100, inputs["health"]) for value in (base, new)] for key in CASES[spec]]


def verify(file):
    doc = json.loads(file.read_bytes())
    check(checksum(doc["books"]) == "5d5e5120d5b1a4ed0a9b20cb0351d2e44eeeadfb28eef1b4f84a45e11fbab0d3", "books")
    books = read(file)["books"]
    stats = {r["spec"]: r for r in read(PROFILES)}
    samples = read(PROFILES.with_name("healer-mastery.json"))
    results = []
    count = 0
    for data, source, spec in zip(doc["profiles"], samples, CASES, strict=True):
        check(data["spec"] == source["spec"] == spec, "specialization")
        p, m, book = stats[spec], source["mastery"], books[str(spec)]
        fields = dict(spec=spec, rating=m["rating_normalized"], value=float(m["value"]),
                      bonus=float(m["rating_bonus"]), health=source["health"])
        if spec == 256:
            fields["grace"] = True
        for row, option, delta in zip(data["rows"], p["options"], source["changes"], strict=True):
            ident, gain = option["item"], row["roleGain"]
            check((row["itemId"], row["currentItemId"], row["slotType"], row["verification"]) ==
                  (ident, option["old"], option["slot"], "variant_verified"), "variant")
            check(gain["metric"] == "intellect" and gain["mastery"] == delta and
                  all(gain[k] == v for k, v in option["delta"].items()), "stats")
            model = gain["model"]
            sens = model["sensitivity"]
            compare(sens["inputs"], fields, (spec, ident))
            params = [factors(p["stats"], d) for d in ({}, option["delta"])]
            direct = book[-1] if spec != 264 else book[1]
            check(model["spell"] == direct.get("effect", direct["id"]), "direct spell")
            amounts = [float(power * direct["direct"] * (1+crit) * (1+vers) / max(Q(".75"), direct["cast"]/haste))
                       for power, haste, crit, vers in params]
            for k, value in zip(("before", "after", "percent"), [*amounts, 100*(amounts[1]/amounts[0]-1)]):
                compare(model[k], value, (spec, ident, k))
            statuses = []
            for run, cases in zip([model["trials"], *sens["runs"]],
                                  [[None, None], *scenarios(source, delta)], strict=True):
                changes = []
                for party, pair in zip((False, True), run, strict=True):
                    expected = [replay(book, param, party, mastery=case)
                                for param, case in zip(params, cases, strict=True)]
                    compare(pair, dict(zip(("base", "swap"), expected)), (spec, ident, party, cases[0]))
                    count += 2
                    changes.append(expected[1]["hps"] - expected[0]["hps"])
                statuses.append(outcome(changes))
            decision = dict(baseline=statuses[0], eligible=all(s == "gain" for s in statuses),
                            checks=[dict(key=key, status=status) for key, status in zip(CASES[spec], statuses[1:], strict=True)])
            check(decision == row["decision"] and row["decision"]["eligible"] is decision["eligible"], "route")
            results.append(dict(spec=spec, item=ident, **decision))
    check(len(doc["grid"]) == 486, "grid size")
    grid = iter(doc["grid"])
    for inputs in samples:
        spec = inputs["spec"]
        for (case, _), haste, crit, party in product(scenarios(inputs, 0), (50,75,100,105,125,150,200,250,500),
                                                    (0,25,100), (False,True)):
            params = (2400, Q(haste,100), Q(crit,100), Q(8,100))
            expected = replay(books[str(spec)], params, party, mastery=case)
            compare(next(grid), dict(spec=spec, haste=haste/100, crit=crit/100, party=party, trial=expected),
                    (spec, case[0], haste, crit, party))
    check(next(grid, None) is None and len(doc["grid"]) == 486, "grid")
    return dict(searchTrials=count, controls=len(doc["grid"]), rows=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    print(json.dumps(verify(parser.parse_args().file), indent=2))
