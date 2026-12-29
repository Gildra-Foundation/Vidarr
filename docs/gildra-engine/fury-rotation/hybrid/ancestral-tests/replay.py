from pathlib import Path
import subprocess
import csv
import hashlib
import sys

here = Path(__file__).resolve().parent


def arguments(path):
    if path.name in ("time.csv", "times.csv"):
        return None
    with path.open() as f:
        rows = list(csv.DictReader(f))
    mode = path.name.split("-")[0]
    keys = {(r["ms"], r["groups"], r["seed"]) for r in rows}
    if len(keys) != 1:
        raise ValueError(path)
    return (mode, "4" if mode == "paired" else "1", *keys.pop())


def replay(binary):
    count = 0
    for series in ("ancestral-control", "ancestral-groups"):
        root = here.parent / series / "runs"
        for path in sorted(root.rglob("*.csv")):
            args = arguments(path)
            if args is None:
                continue
            got = subprocess.check_output([binary, *args])
            if got != path.read_bytes():
                raise ValueError(path)
            print(
                path.relative_to(here.parent),
                hashlib.sha256(got).hexdigest(),
                flush=True,
            )
            count += 1
    if count != 32:
        raise ValueError(count)


if __name__ == "__main__":
    replay(sys.argv[1])
