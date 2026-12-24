"""Reproduce the 21 before/after comparisons at the queue change."""

import json
import subprocess

BASE = "2dc024b"
UPDATE = "4ae79f9"
ROOT = "standalone/retail-formulas"


def load(rev, path):
    return json.loads(subprocess.check_output(["git", "show", f"{rev}:{ROOT}/{path}"]))


def compare(path):
    final = path.replace("_screen.json", "_final.json")
    if load(BASE, final) != load(UPDATE, final):
        raise ValueError(f"{path} changed SimC verification")
    before, after = [load(rev, path) for rev in (BASE, UPDATE)]
    keys = ("grid", "talents", "bows", "method", "shortlist")
    if any(before[k] != after[k] for k in keys):
        raise ValueError(f"{path} changed inputs or finalist order")
    if load(BASE, final)["final"]["shortlist"] != before["shortlist"]:
        raise ValueError(f"{path} checked a different shortlist")
    changes = []
    for r in (before, after):
        expected = list(map(str, range(len(r["grid"]))))
        if (
            list(r["scores"]) != expected
            or sorted(map(int, expected), key=lambda k: -r["scores"][str(k)]["dps"])[:5]
            != r["shortlist"]
        ):
            raise ValueError(f"{path} invalid ranking")
    for a, b in zip(before["scores"].values(), after["scores"].values(), strict=True):
        if (a["n"], a["seed"]) != (b["n"], b["seed"]):
            raise ValueError(f"{path} unmatched sampling")
        if a != b:
            changes.append(100 * abs(b["dps"] / a["dps"] - 1))
    return len(changes), max(changes, default=0.0)


if __name__ == "__main__":
    files = subprocess.check_output(
        ["git", "ls-tree", "--full-tree", "--name-only", f"{BASE}:{ROOT}"], text=True
    ).splitlines()
    results = [
        compare(p)
        for p in files
        if p.startswith("mixed_") and p.endswith("_model_screen.json")
    ]
    print(
        len(results),
        sum(n > 0 for n, _ in results),
        sum(n for n, _ in results),
        max(d for _, d in results),
    )
