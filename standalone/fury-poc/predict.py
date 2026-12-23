"""Rust predictions using only prepared stats."""

import json, sys, subprocess
from pathlib import Path

out = {}
for i, (key, v) in enumerate(json.loads(Path("inputs/stats.json").read_text()).items()):
    seed = 417110 + i
    line = (
        subprocess.check_output(
            [sys.argv[1], "10000", str(seed), *map(str, v)], text=True
        )
        .splitlines()[-1]
        .split()
    )
    out[key] = [float(line[1]), float(line[3]) / 1.96]
    print(key, line[1], flush=True)
Path("predictions.json").write_text(json.dumps(out, indent=2) + "\n")
