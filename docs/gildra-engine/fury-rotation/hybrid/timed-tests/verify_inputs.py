"""Read each historical manifest against its own tree without switching branches."""

from hashlib import sha256
from pathlib import Path
import posixpath
import subprocess

HERE = Path(__file__).resolve().parent
PROJECT = "docs/gildra-engine/fury-rotation/hybrid"
SOURCES = [
    ("cd8086bf", "view-boundary", "retail-market"),
    ("80704542", "racial-basis", "retail-formulas"),
    ("5ada76ef", "racial-priority", "retail-formulas"),
    ("847fdd19", "racial-clock", "retail-formulas"),
    ("8ccd5db0", "blood-fury", "retail-formulas"),
    ("801e782f", "rend-conductivity", "retail-formulas"),
    ("3fc5f1e1", "orc-troll-admission", "retail-market"),
    ("ba96daf6", "racial-queue", "retail-market"),
    ("e1c64768", "blood-fury", "retail-formulas", "mutations.sha256"),
    ("e81614c3", "racial-haste-market", "retail-market"),
    ("8b30a481", "racial-haste-batch", "retail-market"),
    ("cc7a0e2c", "racial-idle", "retail-formulas"),
    ("33088eac", "racial-queue-recheck", "retail-market"),
    ("f79d98bd", "racial-batch-recheck", "retail-market"),
    ("93004337", "racial-profiles", "retail-formulas"),
    ("b4d95b0c", "racial-cost", "retail-formulas"),
    ("9f6cecd9", "racial-seeds", "retail-market"),
]


def blob(revision, path):
    return subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=HERE)


def check(revision, report, crate, name="inputs.sha256"):
    manifest = f"{PROJECT}/{report}/{name}"
    source = blob(revision, manifest)
    if source != (HERE.parent / report / name).read_bytes():
        raise ValueError(f"{report} manifest changed")
    files = set()
    for line in source.decode().splitlines():
        digest, raw = line.split("  ", 1)
        path = posixpath.normpath(f"standalone/{crate}/{raw}")
        if path.startswith("../") or path in files:
            raise ValueError(path)
        got = sha256(blob(revision, path)).hexdigest()
        if got != digest:
            raise ValueError((report, path, got, digest))
        files.add(path)
    if not files:
        raise ValueError(report)
    print(revision, report, len(files), sha256(source).hexdigest())


if __name__ == "__main__":
    for record in SOURCES:
        check(*record)
