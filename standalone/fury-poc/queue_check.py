"""Measure sensitivity to the queue lag option with all gear fixed."""

from trials import cases, opts
from pathlib import Path
import tempfile, subprocess, sys, json

with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "profile.simc"
    f.write_text(dict(cases())["Elkardia-light_whirl"])
    target = Path(d) / "result.json"
    for lag in (3, 4, 5, 6, 7):
        subprocess.run(
            [
                sys.argv[1],
                str(f),
                *opts,
                "iterations=1001",
                "seed=7412",
                f"queue_lag={lag/1000}",
                f"json={target},version=2",
            ],
            capture_output=True,
            check=True,
        )
        p = json.loads(target.read_text())["sim"]["players"][0]
        print(
            lag,
            [
                (x["name"], round(x["num_executes"]["mean"], 2))
                for x in p["stats"]
                if x["name"] in ["rampage", "bloodbath", "bloodthirst"]
            ],
            round(p["collected_data"]["dps"]["mean"]),
        )
