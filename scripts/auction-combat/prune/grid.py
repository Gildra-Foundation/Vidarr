"""Check ordered events and scores in both offline rotation ledgers."""
import gzip
import json
from pathlib import Path
import sys
from equivalence import prefix

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"rotations"))
from trace_check import grid


def verify(root):
    count = 0
    for spec, seed, targets, n in grid():
        if n == 750:
            continue
        def read(size):
            with gzip.open(root/f"{spec}-{seed}-{targets}-{size}.json.gz") as stream:
                row = json.load(stream)
            if row["case"] != [spec, seed, targets, size]:
                raise ValueError("wrong control")
            return row
        a, b = read(n), read(750)
        for k in ("scores", "events"):
            if len(a[k]) != n or len(b[k]) != 750 or not prefix(a[k], b[k]):
                raise ValueError((spec, seed, targets, n, k))
        count += 1
    return count


if __name__ == "__main__":
    for directory in sys.argv[1:]:
        print(verify(Path(directory)))
