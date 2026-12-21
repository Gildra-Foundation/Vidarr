"""Enumerate Retail tank comparisons in standalone SimulationCraft, without player identifiers."""

import argparse
import hashlib
import json
from pathlib import Path

from verify_mixed_seeds import SEEDS
from verify_tank_alternatives import REV, measure, require


def run(engine, snapshot, output):
    with engine.open("rb") as binary:
        sha = hashlib.file_digest(binary, "sha256").hexdigest()
    require(sha == "969645547806ef7b24d28b339eeaa2d17e3aa2c03972f3da5d28d53676b9304f",
            "Wrong instrumented engine")
    doc = json.loads(snapshot.read_bytes())
    armory = doc["armory"]
    spec = armory["activeSpecializationId"]
    require(spec in (66, 73, 104, 250, 268, 581), "Expected tank")
    choices = [o["target"] for o in doc["options"] if o["target"].get("roleGain")]
    require(choices and len({t["itemId"] for t in choices}) == len(choices), "Ambiguous controls")
    rows = []
    for target in [None, *sorted(choices, key=lambda x: x["itemId"])]:
        row = dict(item=target["itemId"] if target else 0, slot=target["slotType"] if target else None)
        row["single"] = [measure(engine, armory, kind, target) for kind in ("melee", "magic")]
        row["mixed"] = [dict(seed=seed, **measure(engine, armory, "mixed", target, seed=seed))
                        for seed in SEEDS]
        rows.append(row)
        print(spec, row["item"], [r["deaths"] for r in row["single"]+row["mixed"]], flush=True)
        output.write_text(json.dumps(dict(engine=REV, binary=sha, spec=spec, rows=rows), indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("engine", "snapshot", "output"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
