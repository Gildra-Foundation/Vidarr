"""Compile against the existing public library, then measure fresh process runs."""

import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time

HERE = Path(__file__).resolve().parent


def compiler():
    messages = sp.check_output(
        "cargo build --offline --locked --release --lib --message-format=json".split()
    )
    libs = {}
    for line in messages.splitlines():
        obj = json.loads(line)
        if obj["reason"] == "compiler-artifact":
            for value in obj["filenames"]:
                if value.endswith((".rlib", ".so", ".dylib")):
                    libs[obj["target"]["name"]] = Path(value)
    cmd = ["rustc", "--edition=2021"]
    for folder in sorted({p.parent for p in libs.values()}):
        cmd.extend(["-L", f"dependency={folder}"])
    for name in ("serde_json", "flate2", "retail_market"):
        cmd.extend(["--extern", f"{name}={libs[name]}"])
    return cmd


def measure(path, exe, workers, index):
    with path.open("xb") as stream:
        start = time.monotonic_ns()
        with sp.Popen([exe, str(workers)], stdout=stream) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            wall = time.monotonic_ns() - start
            if child.returncode:
                raise RuntimeError(child.returncode)
    return [
        index,
        workers,
        wall,
        usage.ru_utime,
        usage.ru_stime,
        usage.ru_maxrss,
        sha256(path.read_bytes()).hexdigest(),
    ]


def run(root):
    root.mkdir()
    exe = root / "scan"
    sp.run([*compiler(), "-O", HERE / "scan.rs", "-o", exe], check=True)
    with (root / "times.csv").open("x") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow("run workers wall_ns user_s system_s rss_kib digest".split())
        for i, workers in enumerate([1, 2, 2, 1, 1, 2]):
            path = root / f"{i}.json"
            result = measure(path, exe, workers, i)
            print(*result, flush=True)
            writer.writerow(result)
            f.flush()
            if i == 0:
                reference = path.read_bytes()
                (root / "scan.json").write_bytes(reference)
            elif path.read_bytes() != reference:
                raise ValueError(f"nondeterministic output at run {i}")
    kits = {
        r["key"]: r["kit"] for rows in json.loads(reference) for r in rows if "key" in r
    }
    (root / "kits.json").write_text(json.dumps(kits, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
