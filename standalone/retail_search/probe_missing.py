"""Diagnose absent stock profiles without certifying naked controls for ranking."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from .simc_live import MANIFEST, check_report

ROOT = Path(__file__).parents[1] / "retail-formulas/tests"


def probe(binary, spec, name):
    cls, specialization = name.lower().split("_", 1)
    race = "dracthyr" if cls == "evoker" else "dwarf"
    options = [
        f"{cls}=control",
        f"spec={specialization}",
        "level=90",
        "role=spell",
        f"race={race}",
        "threads=1",
        "iterations=11",
        "seed=404",
        "fixed_time=1",
        "max_time=120",
        "vary_combat_length=0",
        "fight_style=Patchwerk",
    ]
    row = dict(name=name, options=options)
    with tempfile.TemporaryDirectory() as work:
        report = Path(work) / "control.json"
        process = subprocess.run(
            [binary, *options, f"json2={report}"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if process.returncode:
            return dict(
                row,
                status="rejected",
                exit_code=process.returncode,
                diagnostic=process.stderr.strip()[:500],
            )
        data = json.loads(report.read_bytes())
        try:
            sample = check_report(data, spec, {}, 10, 404, 120)
        except (ValueError, KeyError) as error:
            return dict(row, status="invalid_report", diagnostic=str(error))
        return dict(
            row,
            status="positive_control" if sample["dps"] > 0 else "no_damage",
            sample=sample,
        )


def main(binary):
    records = [
        json.loads((ROOT / f"market_{tier}.json").read_bytes())["results"]
        for tier in ("MID1", "MID2")
    ]
    controls = {
        spec: probe(binary, int(spec), name)
        for spec, (_, name) in MANIFEST["specs"].items()
        if all(rows[spec]["status"] == "missing_profile" for rows in records)
    }
    print(json.dumps(controls, indent=2, allow_nan=False))


if __name__ == "__main__":
    main(sys.argv[1])
