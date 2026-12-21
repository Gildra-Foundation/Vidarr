"""Reproduce the two-preset equipment-slot comparison for each native combat profile."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path

from calibrate import Scorer, SPECS, SLOTS, digest, measure, preset


def profile_slots(data, spec, source):
    engine, profile = preset(data, spec)
    if source == "comparison":
        if engine == "paladin":
            bootstrap = json.loads((data / "bootstrap.json").read_text())
            profile = bootstrap["presets"][spec.removeprefix("paladin-")].copy()
        else:
            bootstrap = json.loads((data / "spec-bootstrap.json").read_text())
            gear = bootstrap["gear"]["profiles"][spec]["gear"]
            profile["gear_slots"] = [
                dict(slot=SLOTS.get(row.get("gear_slot"), row["slot"]), id=row["id"])
                for row in gear if row.get("id")
            ]
    if engine == "paladin":
        slots = [slot for slot, item in profile["gear"].items() if item]
    else:
        reverse = {value: key for key, value in SLOTS.items()}
        if spec.split("-")[0] not in ("druid", "shaman", "paladin"):
            reverse[SLOTS["ranged"]] = "ranged"
        slots = [reverse[row["slot"]] for row in profile["gear_slots"] if row["id"]]
    return engine, dict(profile, duration=120), slots


def verify(bundle, reports):
    expected = {(spec, source) for spec in SPECS for source in ("forever", "comparison")}
    if len(reports) != len(expected) or {(r["spec"], r["source"]) for r in reports} != expected:
        raise ValueError("Incomplete class or preset coverage")
    for report in reports:
        engine, profile, slots = profile_slots(bundle / "data", report["spec"], report["source"])
        if (report["engine"], report["inputs"], report["profileHash"]) != (engine, profile, digest(profile)):
            raise ValueError("Profile mismatch")
        if report["referenceSlot"] != slots[0] or report["iterationsPerSeed"] != 32:
            raise ValueError("Unexpected calibration settings")
        seeds = (490010, 890010)
        if [c["seed"] for c in report["controls"]] != list(seeds):
            raise ValueError("Missing controls")
        coords = [(s, k, v, p) for s in seeds for k in ("StatHitRating", "StatCritRating")
                  for v in (4, 14) for p in slots]
        rows = report["weights"]
        if [(r["seed"], r["stat"], r["step"], r["slot"]) for r in rows] != coords:
            raise ValueError("Missing or repeated slot probe")
    return sum(not row["matchesFirstSlotPerFight"] for r in reports for row in r["weights"])


def provenance(bundle):
    files = [bundle / "gildra_score", *sorted((bundle / "data").glob("*.json"))]
    return {str(p.relative_to(bundle)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def archive(bundle, reports):
    reports = sorted(reports, key=lambda x: (x["spec"], x["source"]))
    return dict(binaryAndData=provenance(bundle), slotDisagreements=verify(bundle, reports), reports=reports)


def write_archive(output, value):
    data = json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
    output.write_bytes(gzip.compress(data, mtime=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        with gzip.open(args.output) as src:
            saved = json.load(src)
        if archive(args.bundle, saved["reports"]) != saved:
            raise ValueError("Archive or native scorer mismatch")
        return

    def run(job):
        spec, source = job
        engine, profile, slots = profile_slots(args.bundle / "data", spec, source)
        with Scorer(args.bundle) as scorer:
            report = measure(scorer, engine, profile, slots, ["StatHitRating", "StatCritRating"],
                             [4, 14], [490010, 890010], 32)
        return dict(report, spec=spec, source=source)

    with ThreadPoolExecutor(2) as pool:
        reports = list(pool.map(run, [(s, p) for s in SPECS for p in ("forever", "comparison")]))
    write_archive(args.output, archive(args.bundle, reports))


if __name__ == "__main__":
    main()
