"""Use Cargo's prebuilt local static libraries without rebuilding any model."""

import json
from pathlib import Path
import subprocess
import sys


def build(stream, output):
    cmd = [
        "rustc",
        "--edition=2021",
        "-C",
        "opt-level=1",
        "-C",
        "codegen-units=1",
        Path(__file__).with_name("audit.rs"),
        "-o",
        output,
    ]
    expected = {"serde", "serde_json", "sha2", "flate2", "retail_formulas"}
    for record in map(json.loads, stream):
        for file in record.get("filenames", []):
            if not file.endswith((".rlib", ".so")):
                continue
            cmd.extend(["-L", "dependency=" + str(Path(file).parent)])
            name = record["target"]["name"]
            if name in expected:
                cmd.extend(["--extern", f"{name}={file}"])
                expected.remove(name)
    if expected:
        raise ValueError(f"missing libraries {expected}")
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    build(sys.stdin, sys.argv[1])
