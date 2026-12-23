"""Probe the pinned binary for default DPS actions absent from the source directory."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from source import BUILD, LEVEL, REVISION


def probe(sim, spec):
    actor, role = spec.lower().split("_", 1)
    with tempfile.TemporaryDirectory() as tmp:
        actions = Path(tmp) / "actions.simc"
        result = subprocess.run(
            [
                sim,
                f"{actor}=Probe",
                f"level={LEVEL}",
                f"spec={role}",
                "role=spell",
                "iterations=1",
                "threads=1",
                f"save_actions={actions}",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=60,
        )
        log = result.stdout
        if BUILD not in log or f"git build HEAD {REVISION}" not in log:
            raise ValueError(log[:400])
        if result.returncode:
            if "not currently supported" not in log or "No active players" not in log:
                raise RuntimeError(log[:400])
            return dict(status="unsupported", actions=[])
        lines = [s for s in actions.read_text().splitlines() if s.startswith("actions")]
        return dict(status="profile-specific" if lines else "empty", actions=lines)


def main(sim):
    with open("apl_coverage.tsv") as f:
        specs = [
            row["spec"]
            for row in csv.DictReader(f, delimiter="\t")
            if row["file"] == "missing"
        ]
    result = {name: probe(sim, name) for name in specs}
    print(
        json.dumps(
            dict(
                build=BUILD, revision=REVISION, level=LEVEL, role="spell", probes=result
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main(sys.argv[1])
