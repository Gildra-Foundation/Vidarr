"""Reconcile queued Retail searches with the standalone and single-search tank controls."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

import gear_tank_load
import gear_tank_roster
from gear_tank_alternatives import compare
from verify_mixed_seeds import SEEDS
from verify_tank_alternatives import require


GROUPS = {"four": [250, 104, 66, 73], "pair": [268, 581]}
PROFILES = ["melee", "magic", "mixed"]
ENGINE = "SimulationCraft 1210-01 · 8845492"


def read(path):
    return json.loads(path.read_bytes())


def check_targets(targets):
    baseline, winners = {}, {}
    streams = Counter()
    streams.update([(0, None, "melee", None), (0, None, "magic", None)])
    streams.update((0, None, "mixed", str(seed)) for seed in SEEDS)
    slots = set()
    for row in sorted(targets, key=lambda x: (-x["percent"], -x["gain"], x["item"])):
        slot, item = row["slot"], row["item"]
        name = slot.lower().replace("_1", "1").replace("_2", "2")
        require(slot not in winners and row["before"] > 0 and row["percent"] > .001
                and math.isclose(100*(row["after"]/row["before"]-1), row["percent"], abs_tol=1e-8),
                "Invalid slot order or effective health")
        trials = row["tank"]
        require(len(trials) == 3 or (len(trials) == 2 and slot in slots), "Missing leading encounter")
        slots.add(slot)
        safe = True
        for profile, trial, verdict in zip(PROFILES[:len(trials)], trials, row["comparisons"], strict=True):
            for seed in SEEDS if profile == "mixed" else [None]:
                streams[item, name, profile, str(seed) if seed else None] += 1
            a, b = trial["before"], trial["after"]
            require(trial["engine"] == ENGINE and baseline.setdefault(profile, a) == a, "Changed engine or baseline")
            for r in (a, b):
                require(r["profile"] == profile and r["samples"] == (3745 if profile == "mixed" else 749)
                        and type(r["deaths"]) is int and 0 <= r["deaths"] <= r["samples"]
                        and all(0 <= r[k] < math.inf for k in ("dtps", "dtpsStandardError", "healing", "absorption")),
                        "Invalid encounter")
            kind = compare(a, b)
            require(verdict["kind"] == kind, "Incorrect damage decision")
            if kind != "deaths":
                require(math.isclose(verdict["delta"], b["dtps"]-a["dtps"], abs_tol=1e-6) and
                        math.isclose(verdict["margin"], 1.96*(a["dtpsStandardError"]+b["dtpsStandardError"]),
                                     abs_tol=1e-6), "Invalid confidence bound")
            safe &= kind in ("lower", "uncertain")
        require(not safe or len(trials) == 3, "Missing mixed comparisons for a possible winner")
        require(row["eligible"] is safe, "Incorrect route decision")
        if safe:
            winners[slot] = item
    require(bool(winners), "No verified route")
    return streams, winners


def reference(folder, spec, targets, winners):
    if spec in GROUPS["four"]:
        expected = gear_tank_roster.audit(folder, spec)["accepted"]
        rows = read(folder/f"parallel{spec}.json")["rows"]
        checks = [r for r in rows if r["eligible"]]
    else:
        expected = gear_tank_load.audit(folder, spec)["accepted"]
        rows = read(folder/"fast"/f"all{spec}-bench.json")["rows"]
        checks = [dict(r, item=r["itemId"]) for r in rows if r.get("tank")]
        require(len(checks) == len(targets), "Different all-slot workload")
    require(all(winners.get(slot) == item for slot, item in expected.items()), "Different route from control")
    remaining = list(targets)
    for check in checks:
        match = next((r for r in remaining if all(r[key] == check[key] for key in
                      ("slot", "item", "eligible", "tank", "comparisons", "percent", "gain"))), None)
        require(match is not None, "Different measurements from reference")
        remaining.remove(match)
    return len(checks)


def reused_streams(row, expected):
    # Separate sources yield identical prepared changes and equipment.
    # Blood only reached the two initial profiles for these lower-ranked items.
    controls = {
        271535: ([(2894, 270923), (2895, 270909)], "632230a2a272117cd280e9f8ccd9a9d9ce02878a512a3d405db6b8ae01420657"),
        271540: ([(2882, 270927), (2895, 270909)], "37a2bca503caf55784a791761d32fbd50b5a23adcd014290241e732903642970"),
    }
    profiles = 7
    if row["spec"] == 250:
        profiles = 2
        controls = {
            271473: ([(2871, 270921), (2895, 270909)], "2fb4d7eb6e6016a3a34fca6579d979b1bbae4bdc801939faac391fadf1ebcfa3"),
            271477: ([(2882, 270929), (2895, 270909)], "f047d816c261ebe7ae381d09e79b4f4671ea51f256e66444864c57f981fb1300"),
        }
    for item, (sources, digest) in controls.items():
        targets = [t for t in row["targets"] if t["item"] == item]
        require(len(targets) == 2 and {(t.get("encounter"), t.get("token")) for t in targets} == set(sources)
                and all(t["activity"] == "venomous-abyss:heroic" for t in targets)
                and targets[0]["tank"] == targets[1]["tank"], "Missing token source or different readings")
        attempts = [a for a in row["attempts"] if a["item"] == item]
        require(len(attempts) == profiles and all(a.get("digest") == digest for a in attempts), "Different equipped variant")
        keys = [k for k in expected if k[0] == item]
        require(len(keys) == profiles and all(expected[k] == 2 for k in keys), "Incomplete repeated profile")
        for key in keys:
            expected[key] -= 1


def audit(doc, group, folder, *, reuse=False, admission=False):
    rows = doc["rows"]
    width = 1 if admission else 2
    require(doc["peakSearch"] == width and doc["peak"] == 2 and [r["spec"] for r in rows] == GROUPS[group],
            "Unexpected roster or concurrency")
    ready, events, results = [], [], []
    for i, row in enumerate(rows):
        spec, start, end = row["spec"], row["start"], row["end"]
        require(row["initial"] == ("queued" if i >= width else "running") and
                row.get("position") == (i-width+1 if i >= width else None) and
                row["terminal"] == "completed" and row["error"] is None and
                0 <= row["created"] <= start < end <= row["observed"] <= doc["elapsed"]
                and end-start < 600_000, "Queue or timeout failure")
        if admission:
            require(row["created"] <= row["requested"] <= start and start-row["created"] < 1_800_000,
                    "Unbounded or impossible reservation")
            if i >= 2:
                require(row["requested"] >= rows[i-2]["end"], "More than two tasks admitted")
        if i >= width:
            ready.sort()
            require(start >= ready.pop(0), "Queue bypass")
        ready.append(end)
        coverage, status = row["coverage"], row["status"]
        count = coverage["executions"]
        hits = {250: 4, 581: 14}.get(spec, 0) if admission else (14 if reuse and spec == 581 else 0)
        require(coverage["simulations"] == count + hits and coverage.get("cacheHits") == hits,
                "Invalid reuse count")
        require(count == status["fights_201"] == len(row["fights"]) == len(row["attempts"])
                and coverage["instancesChecked"] == 10 and coverage["lootItemsChecked"] == 340
                and coverage["exactVariants"] > 0 and not coverage["unsupportedSources"]
                and status["catalog_200"] >= 485 and all(key.endswith("_200") or key in
                ("blizzard_429", "fights_201") for key in status), "Missing source or worker failure")
        progress = [p for p in row["progress"] if p["phase"] == "simulating"]
        require([p["completed"] for p in progress] == list(range(count+1)) and progress[-1]["total"] == count
                and all(p["completed"] <= p["total"] and start <= p["ms"] <= end for p in progress),
                "Incorrect execution progress")
        for t, dur, code in row["fights"]:
            require(code == 201 and start <= t < t+dur <= end and dur < 50_000, "Invalid worker timing")
            events.extend([(t, 1), (t+dur, -1)])
        require(sorted(t for t, _, _ in row["fights"]) == sorted(a["ms"] for a in row["attempts"]),
                "Missing worker request")
        expected, winners = check_targets(row["targets"])
        if hits:
            reused_streams(row, expected)
        actual = Counter((a["item"], a.get("slot"), a["profile"], a.get("seed")) for a in row["attempts"])
        require(actual == expected, "Different items, profiles or seeds")
        matched = reference(folder, spec, row["targets"], winners)
        results.append(dict(spec=spec, waitMs=start-row["created"], elapsedMs=end-start, calls=count,
                            matched=matched, accepted=winners, responses=status, limited=coverage["searchLimited"]))
    active = peak = 0
    for _, delta in sorted(events):
        active += delta
        peak = max(active, peak)
    require(active == 0 and peak == 2, "Unbounded or serial worker access")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("groups", nargs="+", choices=GROUPS)
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument("--admission", action="store_true")
    args = parser.parse_args()
    print(json.dumps({g: audit(read(args.folder/(g+".json")), g, args.reference, reuse=args.reuse, admission=args.admission) for g in args.groups}, indent=2))
