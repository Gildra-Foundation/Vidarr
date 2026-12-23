"""Measure the Fury-specific effect mask for Slayer's Malice with paired seeds."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from demise_reference import actions
from rage_reference import sources


def damage(sim, enabled):
    args = actions(15)
    if enabled:
        args = [
            a + "/slayers_malice:1" if a.startswith("hero_talents=") else a
            for a in args
        ]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fight.json"
        subprocess.run(
            [
                sim,
                "tests/rage.simc",
                "max_time=210",
                "debug=0",
                "seed=558021",
                "iterations=65",
                *args,
                f"json2={path}",
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        doc = json.loads(path.read_text())
    player = doc["sim"]["players"][0]
    if (
        doc["git_revision"] != "18428cd"
        or player["collected_data"]["dps"]["count"] != 64
        or doc["sim"]["options"]["seed"] != 558021
    ):
        raise ValueError("Unexpected SimC input")
    return {
        s["name"]: s["actual_amount"]["mean"]
        for s in sources(player["stats"])
        if s.get("actual_amount", {}).get("mean", 0) > 0
    }


if __name__ == "__main__":
    base = damage(sys.argv[1], False)
    active = damage(sys.argv[1], True)
    if base.keys() != active.keys():
        raise ValueError("Inconsistent action sets")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["action", "before", "after"])
    for key in sorted(base):
        writer.writerow([key, base[key], active[key]])
