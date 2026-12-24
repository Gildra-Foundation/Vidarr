"""Verify what changed when critical damage moved from launch to impact."""

import statistics
import subprocess
from queue_audit import ROOT, load

BEFORE, AFTER = "9c955b9", "1e040f5"


def saved(rev, path):
    return subprocess.check_output(
        ["git", "show", f"{rev}:{ROOT}/{path}"], text=True
    ).splitlines()


def summary(rev):
    rows = [r.split() for r in saved(rev, "tests/marks_repeats.txt")[1:]]
    print(
        rev, statistics.mean(float(r[2]) for r in rows), max(float(r[3]) for r in rows)
    )
    return [(r[0], r[1]) for r in rows]


def compare(path):
    def read(rev):
        data = load(rev, path)
        final = (
            load(rev, path.replace("_screen.json", "_final.json"))
            if path.startswith("mixed_")
            else data
        )
        keys = final["final"]["shortlist"]
        scores = data["scores"]
        if (
            list(scores) != list(map(str, range(len(data["grid"]))))
            or sorted(map(int, scores), key=lambda k: -scores[str(k)]["dps"])[:5]
            != keys
            or data.get("shortlist", keys) != keys
        ):
            raise ValueError(f"{path} stale finalists")
        return data, keys, final["final"]

    a, old, f = read(BEFORE)
    b, new, g = read(AFTER)
    if any(a[k] != b[k] for k in ("grid", "bows", "talents", "method")):
        raise ValueError(f"{path} changed inputs")
    if old == new and f != g:
        raise ValueError(f"{path} unexpected final change")
    changes = []
    for x, y in zip(a["scores"].values(), b["scores"].values(), strict=True):
        if any(x.get(k) != y.get(k) for k in ("n", "seed", "analytic")):
            raise ValueError(f"{path} unmatched trials")
        changes.append(abs(y["dps"] / x["dps"] - 1) * 100)
    if old != new:
        print(path, old, new, max(changes))
    return old != new


if __name__ == "__main__":
    if summary(BEFORE) != summary(AFTER):
        raise ValueError("Unmatched control series")
    files = subprocess.check_output(
        ["git", "ls-tree", "--full-tree", "--name-only", f"{BEFORE}:{ROOT}"], text=True
    ).splitlines()
    for prefix, suffix in (
        ("mixed_", "_model_screen.json"),
        ("sentinel_", "_hybrid.json"),
    ):
        grids = [p for p in files if p.startswith(prefix) and p.endswith(suffix)]
        print(prefix, len(grids), sum(map(compare, grids)))
