"""Audit all-slot Retail tank load measurements, including rejected swaps."""
import argparse
from copy import deepcopy
from collections import defaultdict
import json
import math
from pathlib import Path

from gear_tank_alternatives import compare
from verify_tank_alternatives import require


def timing(doc):
    executions = doc["executions"]
    times = doc["times"]
    require(doc["peak"] == 2 and doc["responses"] == {"201": executions} and
            len(times) == executions and 0 < doc["elapsedMs"] < 600_000 and
            all(0 < n < 50_000 for n in times), "Incomplete or excessively slow run")
    require(max(times) <= doc["elapsedMs"] and sum(times) <= 2*doc["elapsedMs"]+10, "Impossible timing")


def verify(doc):
    spec = doc["spec"]
    slots, candidates = {581: (13, 58), 268: (11, 34)}[spec]
    rows = doc["rows"]
    groups = defaultdict(list)
    for r in rows:
        groups[r["slot"]].append(r)
    require(len(groups) == slots and len(rows) == candidates, "Candidate coverage changed")
    executions = doc["executions"]
    timing(doc)
    baseline = {}
    attempted = 0
    accepted = {}
    for slot, options in groups.items():
        for r in sorted(options, key=lambda x: (-x["percent"], -x["gain"], x["itemId"])):
            require(r["percent"] > .001, "No effective health gain")
            if slot in accepted:
                require(not r["eligible"] and "tank" not in r, "Unexpected lower-ranked swap")
                continue
            attempted += 1
            require(len(r.get("tank", [])) == 3, "Missing comparison")
            safe = True
            for profile, t, decision in zip(("melee", "magic", "mixed"), r["tank"], r["comparisons"], strict=True):
                a, b = t["before"], t["after"]
                require(t["engine"] == "SimulationCraft 1210-01 · 8845492" and
                        baseline.setdefault(profile, a) == a, "Mixed baseline")
                for reading in (a, b):
                    require(reading["profile"] == profile and reading["samples"] == (3745 if profile == "mixed" else 749)
                            and all(0 <= reading[k] < math.inf for k in ("dtps", "dtpsStandardError", "healing",
                                                                         "absorption", "deaths")), "Invalid sample")
                outcome = compare(a, b)
                require(decision["kind"] == outcome, "Wrong damage classification")
                if outcome != "deaths":
                    require(math.isclose(decision["delta"], b["dtps"]-a["dtps"], abs_tol=1e-6) and
                            math.isclose(decision["margin"], 1.96*(a["dtpsStandardError"]+b["dtpsStandardError"]),
                                         abs_tol=1e-6), "Invalid error margin")
                safe &= outcome in ("lower", "uncertain")
            require(r["eligible"] is safe, "Incorrect route decision")
            if safe:
                accepted[slot] = r["itemId"]
    require(executions == 7*(attempted+1), "Incorrect execution count")
    return dict(spec=spec, options=candidates, slots=slots, attempted=attempted,
                accepted=accepted, executions=executions, elapsedMs=doc["elapsedMs"], peak=doc["peak"])


def compare_runs(full, fast):
    result = verify(full)
    timing(fast)
    require(fast["spec"] == full["spec"], "Different character")
    expected = deepcopy(full["rows"])
    seen = set()
    excluded = 0
    for row in sorted(expected, key=lambda x: (-x["percent"], -x["gain"], x["itemId"])):
        if not row.get("tank"):
            continue
        if row["slot"] in seen and any(c["kind"] in ("higher", "deaths") for c in row["comparisons"][:2]):
            require(not row["eligible"], "Winning swap must always run all scenarios")
            row["tank"].pop()
            row["comparisons"].pop()
            excluded += 1
        seen.add(row["slot"])
    require(fast["rows"] == expected, "Different ranking, recommendation or measurement")
    require(fast["executions"] == full["executions"] - 5*excluded, "Wrong number of avoided streams")
    result.update(saved=5*excluded, optimized=fast["executions"], optimizedMs=fast["elapsedMs"])
    return result


def audit(folder, spec):
    name = f"all{spec}-bench.json"
    full = json.loads((folder/name).read_bytes())
    require(full["spec"] == spec, "Unexpected load profile")
    return compare_runs(full, json.loads((folder/"fast"/name).read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    print(json.dumps([audit(folder, spec) for spec in (268, 581)], indent=2))
