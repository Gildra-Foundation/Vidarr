"""Measure the remaining mixed attack swaps for the independent route replay."""

import argparse
import hashlib
import json
from pathlib import Path

from verify_mixed_seeds import SEEDS, summarize
from verify_tank_alternatives import measure, require


def expand(engine, inputs, folder):
    data = json.loads((folder/"seeds.json").read_bytes())
    first = json.loads((folder/"first.json").read_bytes())
    with engine.open("rb") as file:
        require(hashlib.file_digest(file,"sha256").hexdigest() == first["binary"] == data["binary"],
                "Different engine")
    require(summarize(data["rows"]) == data.pop("results"), "Unverified winners")
    for row in data["rows"]:
        spec, seed = row["spec"], row["seed"]
        doc = json.loads((inputs/f"base{spec}-input.json").read_bytes())
        require(doc["armory"]["activeSpecializationId"] == spec and doc["full"], "Wrong snapshot")
        for option in doc["options"]:
            target = option["target"]
            key = str(target["itemId"])
            if not target.get("roleGain") or key in row["tests"]:
                continue
            if seed == SEEDS[0]:
                trial = next(x for x in first["rows"] if x["spec"] == spec and
                             x["itemId"] == target["itemId"])["trials"][0]
            else:
                trial = measure(engine, doc["armory"], "mixed", target, seed=seed)
            row["tests"][key] = trial
    (folder/"expanded.json").write_text(json.dumps(data, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("engine", "inputs", "folder"):
        parser.add_argument(key, type=Path)
    expand(**vars(parser.parse_args()))
