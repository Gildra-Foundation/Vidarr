"""Record selected nodes from SimC's parser for the bundled MID raid profiles."""

import csv
from pathlib import Path
import re
import subprocess
import sys
from source import BUILD, REVISION


def probe(sim, profile):
    encoded = re.search(r"^talents=(\S+)", profile.read_text(), re.M)[1]
    result = subprocess.run(
        [
            sim,
            profile.read_text().split("=", 1)[0] + "=Probe",
            *[
                s
                for s in profile.read_text().splitlines()
                if s.startswith(
                    ("level=", "spec=", "talents=", "main_hand=", "off_hand=")
                )
            ],
            "threads=1",
            "max_time=1",
            "iterations=1",
            "debug=1",
            "actions=wait,sec=1",
            "seed=71400",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    log = result.stdout + result.stderr
    if BUILD + " Live" not in log or f"git build HEAD {REVISION}" not in log:
        raise ValueError((profile, log[-300:]))
    name, count = re.search(
        r"Player '(.+?)': (\d+) tree nodes generated for spec", log
    ).groups()
    if result.returncode:
        if f"Hash '{encoded}':" not in log:
            raise ValueError((profile, log[-400:]))
        return profile.stem, encoded, count, "rejected"
    pairs = re.findall(
        r"Player '"
        + re.escape(name)
        + r"' adding \w+ talent .*?\(node=\d+ entry=(\d+) rank=(\d+)/",
        log,
    )
    if not pairs:
        raise ValueError(profile)
    return profile.stem, encoded, count, " ".join(f"{e}:{n}" for e, n in pairs)


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["profile", "loadout", "nodes", "selected"])
    for profile in sorted((Path(sys.argv[2]) / "profiles").glob("MID[12]/*.simc")):
        writer.writerow(probe(sys.argv[1], profile))
