"""Rebuild every measured stream and compare sorting within each control."""

import csv
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import sys


def report(folder):
    with (folder / "scores.tsv").open() as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    with (folder / "times.csv").open() as source:
        times = list(csv.DictReader(source))
    modes = [
        model + "_" + race
        for model in ["static", "enrage"]
        for race in ["orc", "troll"]
    ]
    seen = set()
    for r in times:
        key = r["model"] + "_" + r["race"]
        if r["mode"] == "base":
            key += "_base"
        raw = ["control\tbranch\trow\tscore\n"] + [
            f"{s['control']}\t{s['branch']}\t{s['row']}\t{s[key]}\n" for s in rows
        ]
        if sha256("".join(raw).encode()).hexdigest() != r["sha256"]:
            raise ValueError(f"{key} lost reproducibility")
        seen.add((r["trial"], key, r["mode"], r["workers"]))
    expected = {
        (str(i), key + ("_base" if m == "base" else ""), m, str(n))
        for i in range(1, 6)
        for key in modes
        for m in ["base", "reuse", "fresh"]
        for n in [1, 4]
        if m != "fresh" or key.startswith("enrage_")
    }
    if seen != expected or len(times) != len(expected):
        raise ValueError("unexpected measurement schedule")
    print("control branch mode min_pct max_pct base_first first overlap_5 moved")
    groups = set()
    for pair, records in groupby(rows, lambda r: (r["control"], r["branch"])):
        batch = list(records)
        if pair in groups or [int(r["row"]) for r in batch] != list(range(128)):
            raise ValueError("bad candidate group")
        groups.add(pair)
        for key in modes:
            base = key + "_base"
            delta = [100 * (float(r[key]) / float(r[base]) - 1) for r in batch]

            def rank(k):
                return sorted(range(128), key=lambda i: -float(batch[i][k]))

            a, b = rank(base), rank(key)
            overlap = len(set(a[:5]) & set(b[:5]))
            moved = sum(i != j for i, j in zip(a, b))
            print(
                *pair,
                key,
                f"{min(delta):.4f}",
                f"{max(delta):.4f}",
                a[0],
                b[0],
                overlap,
                moved,
            )
    if groups != {
        (c, b) for c in ["Elkardia", "Mid1", "Mid2"] for b in ["Thane", "Slayer"]
    }:
        raise ValueError(groups)


if __name__ == "__main__":
    report(Path(sys.argv[1]))
