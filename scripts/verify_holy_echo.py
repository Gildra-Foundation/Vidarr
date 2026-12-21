"""Independent exact-time audit of the Holy priest Echo sensitivity runs."""
import argparse
import json
from fractions import Fraction as Q
from itertools import product
from pathlib import Path

from verify_healer_timing import factors, rate, read
from verify_holy_priest import ACTIVE, ALL, PROFILES, check, compare

# Measured mastery rating differences on the reviewed armory and drop variants.
CHANGES = [-147, -147, 38, 0, 50, -36, 0, 5, 10, -21, -36]


def effect(rating):
    return (8 + rate(Q(rating, 46))) * Q(908437, 100000000)


def outcome(changes):
    one, group = changes
    if one < -1e-6:
        return "both" if group < -1e-6 else "single"
    if group < -1e-6:
        return "party"
    return "gain" if max(changes) > 1e-6 else "flat"


def verify_search(data):
    profile, = [p for p in read(PROFILES) if p["spec"] == 257]
    check(data["mastery"] == dict(rating_normalized=918, rating_bonus=18.129244, value=25.39674), "statistics")
    check(abs(100 * effect(918) - data["mastery"]["value"]) < .00001, "coefficient")
    accepted = []
    for option, row, change in zip(profile["options"], data["rows"], CHANGES, strict=True):
        check((row["item"], row["slot"], row["old"], row["change"]) ==
              (option["item"], option["slot"], option["old"], change), "swap")
        m = row["model"]
        check(m["spell"] == 2061 and m["echo"]["rating"] == 918, "inputs")
        params = [factors(profile["stats"], delta) for delta in ({}, option["delta"])]
        direct = [float(p * Q("6.82") * (1+c) * (1+v) / max(Q(".75"), Q("1.5") / h)) for p, h, c, v in params]
        for k, v in zip(("before", "after", "percent"), [*direct, 100 * (direct[1] / direct[0] - 1)]):
            check(type(m[k]) in (int, float) and abs(m[k] - v) < 1e-6, k)
        decision = {}
        for key, model in (("baseline", m), ("echo", m["echo"])):
            changes = []
            for group, pair in zip((False, True), model["trials"], strict=True):
                base, swap = [compare(pair[side], ACTIVE, params[i], group,
                                      (row["item"], key, group, side),
                                      effect(918 + i * change) if key == "echo" else None) for i, side in enumerate(("base", "swap"))]
                changes.append(swap - base)
            decision[key] = outcome(changes)
        decision["eligible"] = decision["baseline"] == decision["echo"] == "gain"
        check(row["decision"] == decision and row["decision"]["eligible"] is decision["eligible"], "route")
        if decision["eligible"]:
            accepted.append(row["item"])
    check(accepted == [251127, 268218], "recommendations")
    return accepted


def verify(data):
    accepted = verify_search(data)
    controls = product(zip([[], [2050], [596], [596, 2050], [596, 2050, 1246517], ACTIVE, ALL],
                           [0, 918, 1380, 1841, 2300, 2760, 3681], strict=True),
                       [50, 75, 100, 105, 113, 125, 150, 200, 250, 500], [0, 25, 95, 100], [False, True])
    for n, (r, ((ids, rating), haste, crit, party)) in enumerate(zip(data["grid"], controls, strict=True)):
        check(r["party"] is party and r["rating"] == rating and r["haste"] == haste/100 and r["crit"] == crit/100, n)
        compare(r["trial"], ids, (2400, Q(haste, 100), Q(crit, 100), Q(8, 100)), party, n, effect(rating))
    return dict(searchTrials=88, controls=560, routes=accepted)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    print(json.dumps(verify(json.loads(parser.parse_args().file.read_bytes()))))
