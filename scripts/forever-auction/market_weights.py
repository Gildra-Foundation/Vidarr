"""Measure market-unit marginal DPS on both gear presets of every ForeverSims profile."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path

from calibrate import SPECS, Scorer, measure
from market_stats import INVENTORY, changes_for
from slot_ratings import profile_slots, provenance, write_archive


def fields(engine):
    supported = []
    unsupported = []
    for name in INVENTORY["marketStatIndices"]:
        try:
            changes_for(name,1,engine)
            supported.append(name)
        except ValueError:
            unsupported.append(name)
    return supported,unsupported


def verify(bundle,reports):
    expected = {(spec,source) for spec in SPECS for source in ("comparison","forever")}
    if len(reports) != len(expected) or {(r["spec"],r["source"]) for r in reports} != expected:
        raise ValueError("Missing or repeated market profile")
    for row in reports:
        engine,profile,slots = profile_slots(bundle/"data",row["spec"],row["source"])
        keys,missing = fields(engine)
        if (row["engine"],row["inputs"],row["unsupported"]) != (engine,profile,missing) or "wrist" not in slots:
            raise ValueError("Changed inputs or stat coverage")
        coordinates = [(seed,"wrist",k,step) for seed in (1704101,1814101) for k in keys for step in (4,14)]
        actual = [(w["seed"],w["slot"],w["stat"],w["step"]) for w in row["weights"]]
        if coordinates != actual or row["iterationsPerSeed"] != 64:
            raise ValueError("Incomplete market calibration matrix")


def archive(bundle,reports):
    verify(bundle,reports)
    return dict(binaryAndData=provenance(bundle), reports=sorted(reports,key=lambda r:(r["spec"],r["source"])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--check",action="store_true")
    args = parser.parse_args()
    if args.check:
        doc = json.loads(gzip.decompress(args.output.read_bytes()))
        if doc != archive(args.bundle,doc["reports"]):
            raise ValueError("Source or scorer changed")
        return
    def run(job):
        spec,source = job
        engine,profile,_ = profile_slots(args.bundle/"data",spec,source)
        keys,missing = fields(engine)
        with Scorer(args.bundle) as scorer:
            report = measure(scorer,engine,profile,["wrist"],keys,[4,14],[1704101,1814101],64)
        return dict(report,spec=spec,source=source,unsupported=missing)
    jobs = [(s,p) for s in SPECS for p in ("forever","comparison")]
    with ThreadPoolExecutor(2) as pool:
        write_archive(args.output,archive(args.bundle,list(pool.map(run,jobs))))


if __name__ == "__main__":
    main()
