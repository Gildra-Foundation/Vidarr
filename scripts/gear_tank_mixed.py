"""Recompute the three tank comparisons without the private character snapshots."""

import argparse
import json
import math
from pathlib import Path
from statistics import mean

from gear_tank_alternatives import compare, same, verified
from verify_mixed_seeds import SEEDS, summarize
from verify_tank_alternatives import require

ATTACKS = {"melee_main_hand": 58, "spell_nuke": 17}


def check_trial(trial, kind):
    require(trial["samples"] == 749 and trial["profile"] == kind and trial["deaths"] == 0,
            "Incomplete or fatal trial")
    for field in ("dtps", "dtpsStandardError", "healing", "absorption"):
        value = trial[field]
        require(type(value) in (float, int) and math.isfinite(value) and value >= 0, field)
    if kind == "mixed":
        actions = trial["sources"]
        require(set(actions) == set(ATTACKS), "Wrong actions")
        for action, count in ATTACKS.items():
            source = actions[action]
            require(source["executions"] == count and 0 < source["amount"] < math.inf,
                    "Unexpected incoming actions")


def pool(series):
    return dict(profile="mixed", samples=sum(t["samples"] for t in series),
                deaths=sum(t["deaths"] for t in series),
                dtpsStandardError=math.hypot(*(t["dtpsStandardError"] for t in series))/len(series),
                **{f: mean(t[f] for t in series) for f in ("healing", "dtps", "absorption")})


def candidate_identity(rows):
    return sorted((r["itemId"], r["slot"], r["percent"], r["gain"], r["prior"]) for r in rows)


def audit(folder, live=None):
    def read(name):
        return json.loads((folder / (name + ".json")).read_bytes())

    direct, old = read("tank-direct-alternatives"), read("tank-alternatives")
    require(verified(direct, old), "Previous recommendations failed verification")
    trials = {(r["spec"], r["itemId"]): {t["profile"]: t for t in r["trials"]}
              for r in direct["rows"]}
    first = read("first")
    require((folder/"first.json").read_bytes() == (folder/"repeat.json").read_bytes(), "Replay drift")
    require(len(first["rows"]) == len(trials), "Incomplete mixed sample")
    for r in first["rows"]:
        row = trials[r["spec"], r["itemId"]]
        require("mixed" not in row and len(r["trials"]) == 1, "Duplicate measurement")
        row["mixed"] = r["trials"][0]
        check_trial(row["mixed"], "mixed")

    streams = {}
    for name in ("first", "seeds", "melee", "magic", "expanded"):
        doc = read(name)
        require(all(doc[k] == direct[k] for k in ("engine", "binary")), "Different engine")
        if name == "first":
            continue
        kind = "mixed" if name in ("seeds", "expanded") else name
        rows = doc["rows"]
        require([(r["spec"], r["seed"]) for r in rows] ==
                [(spec, seed) for spec in (268, 581) for seed in SEEDS], "Missing or duplicate seed")
        for r in rows:
            spec = r["spec"]
            expected = {251135, 251153}
            if name == "expanded":
                expected = {i for s, i in trials if s == spec and i}
            elif kind != "mixed":
                expected.add(159327)
            require(set(r["tests"]) == set(map(str, expected)), "Different candidates")
            for item, trial in [(0, r["base"]), *((int(i), v) for i, v in r["tests"].items())]:
                check_trial(trial, kind)
                if r["seed"] == SEEDS[0]:
                    require(trial == trials[spec, item][kind], "Different default measurement")
                if kind == "mixed":
                    key = (spec, item, r["seed"])
                    require(streams.setdefault(key, trial) == trial, "Conflicting mixed samples")
        if name != "expanded":
            require(summarize(rows, kind) == doc["results"], "Incorrect pooled summary")

    for (spec, item), row in trials.items():
        series = [streams[spec, item, seed] for seed in SEEDS]
        require(len({t["dtps"] for t in series}) == len(series), "Duplicate random stream")
        row["mixed"] = pool(series)

    winners = {}
    for report in old:
        spec = report["spec"]
        source = trials[spec, 0]
        selected, measured, leaders = {}, set(), {}
        for r in sorted(report["rows"], key=lambda r: (-r["percent"], -r["gain"], r["itemId"])):
            slot, item = r["slot"], r["itemId"]
            if slot in selected:
                continue
            measured.add(item)
            leaders.setdefault(slot, item)
            if all(compare(ref, trials[spec, item][k]) in ("lower", "uncertain")
                   for k, ref in source.items()):
                selected[slot] = item
        winners[spec] = selected
        if live:
            observed = read(live + str(spec))
            require(int(observed["spec"]) == spec, "Unexpected spec")
            executions = 7
            rows = observed["rows"]
            require(len(rows) == 6 and {r["itemId"] for r in rows} == {r["itemId"] for r in report["rows"]},
                    "Different candidate set")
            require(candidate_identity(rows) == candidate_identity(report["rows"]), "Different ranked gear")
            require({r["itemId"] for r in rows if r.get("tank")} == measured, "Wrong fallback order")
            for r in rows:
                item = r["itemId"]
                require(r["eligible"] == (item in selected.values()), "Unsafe recommendation")
                if item not in measured:
                    continue
                profiles = [t["before"]["profile"] for t in r["tank"]]
                if profiles == ["melee", "magic"]:
                    require(item not in leaders.values() and not r["eligible"] and
                            any(compare(source[k], trials[spec, item][k]) == "higher" for k in profiles),
                            "Premature exclusion")
                    executions += 2
                else:
                    require(profiles == ["melee", "magic", "mixed"], "Incomplete comparisons")
                    executions += 7
                for t, decision in zip(r["tank"], r["comparisons"], strict=True):
                    k = t["before"]["profile"]
                    after = trials[spec, item][k]
                    require(math.isclose(decision["delta"], after["dtps"]-source[k]["dtps"], abs_tol=1e-6)
                            and math.isclose(decision["margin"], 1.96*(after["dtpsStandardError"] +
                                                                      source[k]["dtpsStandardError"]), abs_tol=1e-6),
                            "Incorrect uncertainty")
                    require(t["engine"] == "SimulationCraft 1210-01 · 8845492" and
                            same(t["before"], source[k]) and same(t["after"], after) and
                            decision["kind"] == compare(source[k], after), "Service and direct engine differ")
            require(observed["executions"] == executions, "Unexpected number of executions")
    return winners


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--live", choices=("isolated", "dev"))
    print(json.dumps(audit(**vars(parser.parse_args())), indent=2))
