"""Inject one error into each recorded memory row, without touching the source file."""

import csv
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
from check import read, verify

here = Path(__file__).resolve().parent
with (here / "allocations.csv").open() as f:
    rows = list(csv.DictReader(f))


def rejected(invalid, tmp):
    with tmp.open("w") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(invalid)
    try:
        with redirect_stdout(StringIO()):
            verify(read(tmp))
    except ValueError:
        return True
    return False


with tempfile.TemporaryDirectory() as root:
    tmp = Path(root) / "trial.csv"
    if rejected(rows, tmp):
        raise ValueError("valid table")
    for field, replacement in [
        ("peak_bytes", str(32 * 2**20 + 1)),
        ("live_bytes", "0"),
        ("lists", "31"),
        ("candidates", "32"),
        ("rows", "191"),
        ("ratios", "0"),
        ("contrasts", "351"),
        ("positive_se", "161"),
        ("sha256", "f" * 64),
    ]:
        for i, row in enumerate(rows):
            altered = rows.copy()
            altered[i] = {**row, field: replacement}
            if not rejected(altered, tmp):
                raise ValueError((field, i))
        print(field, len(rows), "rejected")
    if not rejected(rows[1:], tmp) or not rejected(rows[:-1] + rows[:1], tmp):
        raise ValueError("incomplete or duplicate row")
    print("inventory 2 rejected")
