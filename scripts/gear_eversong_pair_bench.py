"""Time the M22 native controls after M20 preparation. Requires psutil."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import time

import psutil


def measure(label, case, split):
    env = dict(os.environ, GILDRA_EVERSONG_SPLIT=str(int(split)))
    name = "TestEversong" + case
    command = [
        "go",
        "test",
        "./internal/rotationlab",
        "-run",
        f"^{name}$",
        "-parallel",
        "3",
        "-count=1",
        "-v",
    ]
    peak = 0
    start = time.monotonic()
    with (directory / (label + ".log")).open("w") as log:
        process = psutil.Popen(
            command, cwd=backend, env=env, stdout=log, stderr=subprocess.STDOUT
        )
        while process.poll() is None:
            try:
                rss = sum(
                    child.memory_info().rss
                    for child in process.children(recursive=True)
                    if child.name()
                    in {"rotationlab.tes", "rotationlab.test", binary.name}
                )
                peak = max(peak, rss)
            except psutil.NoSuchProcess:
                pass
            time.sleep(0.1)
    elapsed = time.monotonic() - start
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command)
    output = (directory / (label + ".log")).read_text()
    if f"--- PASS: {name} (" not in output or "SKIP:" in output or not peak:
        raise RuntimeError(f"Unverified run: {label}")
    print(
        json.dumps(
            dict(case=label, elapsed=round(elapsed, 2), peak_rss_kib=peak // 1024)
        ),
        flush=True,
    )


if __name__ == "__main__":
    backend = Path(__file__).resolve().parents[1] / "backend"
    binary = Path(os.environ["GILDRA_ROTATION_SIMC"])
    directory = Path(os.environ["GILDRA_EVERSONG_REPLAY"])
    if not binary.is_absolute() or not directory.is_absolute():
        raise ValueError("Use absolute paths to the binary and prepared slices")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=["full", "hybrid", "split"])
    case = parser.parse_args().case
    for label in ["full", "hybrid", "split"]:
        if case is None or case == label:
            measure(
                label, "Pair" if label == "full" else "HybridPair", label == "split"
            )
