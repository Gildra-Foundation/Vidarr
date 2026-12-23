"""Audit saved rotation results and replay them without loading any SimC data."""

import csv
import json
import subprocess
import sys
from pathlib import Path

details = json.loads(Path("linked_actions.json").read_text())
with Path("linked.csv").open() as f:
    rows = list(csv.DictReader(f))

if [r["profile"] for r in rows] != ["Elkardia", "MID1", "MID2"]:
    raise ValueError("Incomplete comparison")

for row, detail in zip(rows, details, strict=True):
    name = row["profile"]
    if name != detail["profile"] or row["rust_tree"] != row["simc_tree"]:
        raise ValueError(name)
    slayer = row["rust_tree"] == "Slayer"
    keys = (
        ("SlayersStrike", "Bladestorm", "ReapTheStorm", "Unhinged")
        if slayer
        else ("Lightning",)
    )
    if any(min(detail["rust"][k]) <= 0 for k in keys):
        raise ValueError(f"{name}: inactive hero ability")
    if slayer and "Lightning" in detail["rust"]:
        raise ValueError(f"{name}: leaked Thane action")
    for engine in ("rust", "simc"):
        total = sum(v[1] for v in detail[engine].values())
        expected = float(row[engine + "_dps"])
        if abs(total - expected) > 0.01:
            raise ValueError((name, engine, total, expected))
    if len(sys.argv) > 1:
        result = subprocess.check_output(
            [sys.argv[1], "100000", row["rust_seed"], *detail["inputs"]], text=True
        )
        dps = float(result.splitlines()[-1].split()[1])
        if abs(dps - float(row["rust_dps"])) > 0.001:
            raise ValueError((name, dps, row["rust_dps"]))
    print(name, row["rust_tree"], row["error_pct"], "OK")
