"""Cross-check single-slot Retail routes against a standalone enumeration of each swap."""

import argparse
import json
import math
from pathlib import Path

from gear_tank_alternatives import compare, same
from gear_tank_mixed import check_trial, pool
from verify_mixed_seeds import SEEDS
from verify_tank_alternatives import REV, require

SPECS = (66, 73, 104, 250)


def readings(row):
    melee, magic = row["single"]
    mixed = row["mixed"]
    check_trial(melee, "melee")
    check_trial(magic, "magic")
    require(tuple(t["seed"] for t in mixed) == SEEDS, "Incomplete mixed streams")
    for trial in mixed:
        check_trial(trial, "mixed")
    require(len({t["dtps"] for t in mixed}) == len(SEEDS), "Reused stream")
    return [melee, magic, pool(mixed)]


def verify(spec, direct, search):
    require(direct["engine"] == REV and direct["binary"] ==
            "969645547806ef7b24d28b339eeaa2d17e3aa2c03972f3da5d28d53676b9304f", "Unexpected binary")
    require(direct["spec"] == search["spec"] == spec and spec in SPECS, "Different specialization")
    source = {r["item"]: r for r in direct["rows"]}
    choices = {r["item"]: r for r in search["rows"]}
    require(len(choices) == len(search["rows"]) and len(source) == len(direct["rows"]) and
            {0, *choices} == set(source) and 0 not in choices, "Candidate set differs")
    require({r["slot"] for r in choices.values()} == {"FEET", "WRIST"}, "Missing slot")
    reference = readings(source[0])
    accepted = {}
    attempted = set()
    for item, r in sorted(choices.items(), key=lambda pair: (-pair[1]["percent"], -pair[1]["gain"], pair[0])):
        slot = r["slot"]
        require(slot == source[item]["slot"] and r["before"] > 0 and r["percent"] > .001 and
                math.isclose(r["percent"], 100*(r["after"]/r["before"]-1), abs_tol=1e-8), "Invalid EHP")
        target = readings(source[item])
        verdicts = [compare(a, b) for a, b in zip(reference, target, strict=True)]
        if slot not in accepted:
            attempted.add(item)
            if set(verdicts) <= {"lower", "uncertain"}:
                accepted[slot] = item
        require(r["eligible"] is (accepted.get(slot) == item), "Incorrect recommendation")
        if item not in attempted:
            require("tank" not in r and "comparisons" not in r, "Unexpected extra comparison")
            continue
        require(len(r.get("tank", [])) == 3, "Missing encounter")
        for a, b, verdict, trial, decision in zip(reference, target, verdicts, r["tank"], r["comparisons"], strict=True):
            require(trial["engine"] == "SimulationCraft 1210-01 · 8845492" and same(trial["before"], a) and
                    same(trial["after"], b) and decision["kind"] == verdict, "Different measurement")
            require(math.isclose(decision["delta"], b["dtps"]-a["dtps"], abs_tol=1e-6) and
                    math.isclose(decision["margin"], 1.96*(a["dtpsStandardError"]+b["dtpsStandardError"]),
                                 abs_tol=1e-6), "Invalid uncertainty")
    require(search["executions"] == 7*(1+len(attempted)), "Execution count differs")
    groups = {}
    for item in accepted.values():
        r = choices[item]
        if r["group"] == "dungeon":
            groups.setdefault(r["source"], []).append(r["percent"])
    priority = sorted([dict(id=name, count=len(values), gain=max(values)) for name, values in groups.items()],
                      key=lambda x: (-x["count"], -x["gain"], x["id"]))
    require(search["priority"] == priority, "Incorrect dungeon priorities")
    return dict(spec=spec, options=len(choices), independent=7*len(source), service=search["executions"],
                accepted=accepted, searchLimited=search["limited"])


def audit(folder, spec, serial_only=False):
    serial = (folder/f"serial{spec}.json").read_bytes()
    if not serial_only:
        require(serial == (folder/f"parallel{spec}.json").read_bytes(), "Parallel replay drift")
    return verify(spec, json.loads((folder/f"direct{spec}.json").read_bytes()), json.loads(serial))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--spec", type=int, choices=SPECS)
    parser.add_argument("--serial-only", action="store_true")
    args = parser.parse_args()
    print(json.dumps([audit(args.folder, spec, args.serial_only)
                      for spec in ([args.spec] if args.spec else SPECS)], indent=2))
