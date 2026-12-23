"""One thread, sequential runs, elapsed seconds including process startup."""

import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from offline import arguments, load, resolve
from trials import cases, opts

sim, src, rust, *flags = sys.argv[1:]
if flags not in ([], ["--cached"]):
    raise ValueError(flags)
if not flags:
    from profiles import compile_profile
path = Path("revised_speed.json" if flags else "speed.json")
profiles = dict(cases())
samples = {}
with tempfile.TemporaryDirectory() as folder:
    tmp = Path(folder)
    for i in range(3):
        for profile in json.loads(Path("revised_actions.json").read_text()):
            name = profile["profile"]
            key = name + "-base"
            data = profiles[key]
            start = time.perf_counter()
            build = resolve(load(), data) if flags else compile_profile(sim, key, data)
            args = arguments(build)
            prep = time.perf_counter() - start
            assert args == profile["inputs"]
            f = tmp / "base.simc"
            f.write_text(data)
            report = tmp / "ref.json"
            row = {"prep": prep}
            commands = {
                "rust": [rust, "1000", str(392700 + i), *args],
                "simc": [
                    sim,
                    str(f),
                    *opts,
                    "iterations=1001",
                    f"seed={395700+i}",
                    f"json={report},version=2",
                ],
            }
            for engine in (commands if i % 2 == 0 else reversed(commands)):
                start = time.perf_counter()
                output = subprocess.run(
                    commands[engine], check=True, capture_output=True, text=True
                )
                row[engine] = time.perf_counter() - start
                if engine == "simc":
                    assert "18428cd" in output.stdout
                    dps = json.loads(report.read_text())["sim"]["players"][0][
                        "collected_data"
                    ]["dps"]
                    assert dps["count"] == 1000
                else:
                    assert output.stdout.splitlines()[-1].startswith("DPS ")
            row["total"] = prep + row["rust"]
            samples.setdefault(name, []).append(row)
            print(name, row, flush=True)
for name, runs in samples.items():
    m = {k: statistics.median(r[k] for r in runs) for k in runs[0]}
    print(name, m, m["simc"] / m["rust"], m["simc"] / m["total"])
path.write_text(json.dumps(samples, indent=2) + "\n")
