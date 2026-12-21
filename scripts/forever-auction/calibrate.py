"""Measure profile-specific, forward finite differences in native ForeverSims stat units."""
import argparse
import hashlib
import json
import math
import statistics
import subprocess
from pathlib import Path

from inventory import OUTPUT
from market_stats import changes_for

COVERAGE = json.loads(OUTPUT.read_text())
# Engine slot names differ between the shared and dedicated simulators.
SLOTS = {
    "head": "Head", "neck": "Neck", "shoulders": "Shoulders", "back": "Back",
    "chest": "Chest", "wrist": "Wrist", "hands": "Hands", "waist": "Waist",
    "legs": "Legs", "feet": "Feet", "finger1": "Finger 1", "finger2": "Finger 2",
    "trinket1": "Trinket 1", "trinket2": "Trinket 2", "main_hand": "Main Hand",
    "off_hand": "Off Hand", "ranged": "Ranged / Relic", "relic": "Ranged / Relic",
}
SPECS = {k: v for cls in COVERAGE["classes"].values() for k, v in cls["specs"].items()}


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


class Scorer:
    def __init__(self, bundle, data=None):
        self.binary = bundle / "gildra_score"
        self.data = data or bundle / "data"

    def __enter__(self):
        self.process = subprocess.Popen(
            [self.binary, self.data], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        return self

    def __exit__(self, *exc):
        self.process.stdin.close()
        self.process.stdout.close()
        self.process.wait()

    def score(self, engine, profile, bonus=None):
        request = dict(engine=engine, profile=profile, bonus=bonus)
        self.process.stdin.write(json.dumps(request, allow_nan=False) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(f"Native scorer exited with {self.process.wait()}")
        result = json.loads(line)
        if "error" in result:
            raise ValueError(result["error"])
        scores = result["scores"]
        if len(scores) != profile["iterations"] or not all(math.isfinite(x) for x in scores):
            raise ValueError("Invalid native fight samples")
        return result


def preset(data, spec):
    catalog = json.loads((data / "spec-bootstrap.json").read_text())
    source = catalog["forever_bis"]["profiles"][spec]
    gear = {item["gear_slot"]: item["id"] for item in source["gear"]}
    engine = SPECS[spec]["engine"]
    if engine == "paladin":
        keys = [k for k in SLOTS if k != "ranged"]
        profile = dict(spec=spec.removeprefix("paladin-"), race=source["race"],
                       gear={k: gear.get(k, 0) for k in keys}, enchants={k: "" for k in keys})
    else:
        profile = dict(spec=spec, race=source["race"], targets=1,
                       gear_slots=[dict(slot=SLOTS[k], id=v) for k, v in gear.items()])
    return engine, profile


def paired(control, trial, step):
    if not math.isfinite(step) or step <= 0 or len(control) != len(trial) or len(control) < 2:
        raise ValueError("Paired weights require a positive step and matching samples")
    differences = [(b-a)/step for a,b in zip(control, trial, strict=True)]
    return dict(dpsPerUnit=statistics.mean(differences),
                standardError=statistics.stdev(differences)/math.sqrt(len(differences)),
                identicalFights=differences.count(0.0))


def measure(scorer, engine, profile, slots, stats, steps, seeds, iterations):
    if not slots or not stats or not steps or not seeds:
        raise ValueError("Specify slots, stats, steps and seeds")
    if len(set(slots)) != len(slots) or len(set(steps)) != len(steps) or len(set(stats)) != len(stats):
        raise ValueError("Repeated probe coordinate")
    if iterations < 2 or any(b-a < iterations for a,b in zip(sorted(seeds), sorted(seeds)[1:])):
        raise ValueError("Use independent seed ranges and at least two iterations")
    if any(not math.isfinite(step) or step <= 0 for step in steps):
        raise ValueError("Use positive finite steps")
    for stat in stats:
        changes_for(stat, steps[0], engine)
    for slot in slots:
        if slot not in SLOTS:
            raise ValueError(f"Unknown gear position {slot}")
    rows = []
    controls = []
    for seed in seeds:
        case = dict(profile, iterations=iterations, seed=seed)
        base = scorer.score(engine, case)
        controls.append(dict(seed=seed, dps=statistics.mean(base["scores"]),
                             unresolved=base["unresolved"], unresolvedSets=base.get("unresolvedSets", []),
                             unmodeledStats=base.get("unmodeledStats", {})))
        for stat in stats:
            for step in steps:
                first = None
                for slot in slots:
                    name = SLOTS[slot] if engine == "spec" else slot
                    changes = changes_for(stat, step, engine)
                    if len(changes) == 1:
                        key, value = next(iter(changes.items()))
                        bonus = dict(slot=name, stat=key, amount=value)
                    else:
                        bonus = dict(slot=name, changes=changes)
                    result = scorer.score(engine, case, bonus)
                    scores = result["scores"]
                    if first is None:
                        first = scores
                    changed = {k: result["stats"].get(k,0) - base["stats"].get(k,0)
                               for k in result["stats"] if isinstance(result["stats"][k], (float, int))
                               and result["stats"][k] != base["stats"].get(k,0)}
                    rows.append(dict(seed=seed,slot=slot,stat=stat,step=step,
                                     **paired(base["scores"],scores,step), sheetDelta=changed,
                                     nativeChanges=changes,
                                     unmodeledByEngine=any(k in result.get("unmodeledStats", {}) for k in changes),
                                     matchesFirstSlotPerFight=scores == first))
    return dict(inputs=profile, profileHash=digest(profile), engine=engine,
                iterationsPerSeed=iterations, referenceSlot=slots[0], controls=controls, weights=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--spec", choices=sorted(SPECS), required=True)
    parser.add_argument("--profile", type=Path, help="Override the upstream gear preset with a native profile JSON")
    parser.add_argument("--slots", nargs="+", required=True, choices=SLOTS)
    parser.add_argument("--stats", nargs="+", required=True)
    parser.add_argument("--steps", type=float, nargs="+", required=True)
    parser.add_argument("--seeds", type=int, nargs="+", required=True)
    parser.add_argument("--iterations", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = args.bundle / "data"
    engine, profile = preset(data, args.spec)
    profile.setdefault("duration", 120)
    if args.profile:
        override = json.loads(args.profile.read_text())
        if override["spec"] != profile["spec"]:
            parser.error("Profile spec disagrees with --spec")
        profile = override
    with Scorer(args.bundle) as scorer:
        report = measure(scorer, engine, profile, args.slots, args.stats,
                         args.steps, args.seeds, args.iterations)
        report["binarySha256"] = hashlib.sha256(scorer.binary.read_bytes()).hexdigest()
    report["upstreamRevision"] = (args.bundle/"FOREVERSIMS-REVISION").read_text().strip()
    report["catalogHashes"] = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(data.glob("*.json"))}
    args.output.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
