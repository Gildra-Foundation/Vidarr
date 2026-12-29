"""Time the integration test in fresh processes and reject checksum drift."""

import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from measure_hybrid_scaling import measure

raw = subprocess.check_output(
    [
        "cargo",
        "test",
        "--locked",
        "--offline",
        "--release",
        "--test",
        "fury_profile_plate",
        "--no-run",
        "--message-format=json",
    ]
)
(exe,) = [
    row["executable"]
    for row in map(json.loads, raw.splitlines())
    if row["reason"] == "compiler-artifact" and row.get("executable")
]
expected = Path(sys.argv[1]).read_bytes()
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow("run wall_s user_s sys_s max_rss_kib sha256".split())
with tempfile.TemporaryDirectory() as work:
    for trial in range(1, 4):
        path = Path(work) / f"{trial}.tsv"
        os.environ["VIDARR_PROFILE_PLATE"] = str(path)
        stdout, cost = measure([exe, "--test-threads=1"])
        if (
            b"1 passed; 0 failed; 0 ignored" not in stdout
            or path.read_bytes() != expected
        ):
            raise ValueError(f"mismatch in trial {trial}")
        writer.writerow([trial, *cost.values(), sha256(expected).hexdigest()])
