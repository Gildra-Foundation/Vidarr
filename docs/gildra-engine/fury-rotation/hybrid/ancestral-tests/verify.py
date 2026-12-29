"""Verify every input at its recorded revision, then reconcile Rust suites."""

from pathlib import Path
import csv
import hashlib
import posixpath
import sys
import subprocess

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "confirmation-tests"))
from extract import parse

prefix = "docs/gildra-engine/fury-rotation/hybrid"
versions = {
    "stats": ("58816b0c", "formulas"),
    "tables": ("d2f720e6", "formulas"),
    "priority": ("08598a22", "formulas"),
    "clock": ("b4f51672", "formulas"),
    "market": ("5d330471", "market"),
    "queue": ("cae53954", "market"),
    "market-cutoffs": ("17df0442", "market"),
    "control": ("a7f14623", "formulas"),
    "ties": ("6f38131b", "local"),
    "groups": ("b0d392f1", "formulas"),
    "order": ("0194a21c", "formulas"),
    "resolution": ("ee14f468", "market"),
    "market-order": ("489bf22f", "market"),
    "double": ("6c81c25c", "market"),
    "helmet": ("8af040bd", "market"),
}
suites = {"stats": 8, "tables": 7, "priority": 13, "clock": 9, "market": 13, "order": 6}


def check(ok, what):
    if not ok:
        raise ValueError(what)


def records(name):
    with (here.parent / ("ancestral-" + name) / "mutations.csv").open() as f:
        return list(csv.DictReader(f))


def inputs():
    total = 0
    for name, (rev, kind) in versions.items():
        folder = "ancestral-" + name
        base = f"{prefix}/{folder}" if kind == "local" else "standalone/retail-" + kind

        def read(path):
            return subprocess.check_output(["git", "show", f"{rev}:{path}"], cwd=here)

        manifest = read(f"{prefix}/{folder}/inputs.sha256")
        check(manifest == (here.parent / folder / "inputs.sha256").read_bytes(), folder)
        paths = set()
        for line in manifest.decode().splitlines():
            sha, path = line.split("  ", 1)
            path = posixpath.normpath(f"{base}/{path}")
            check(path not in paths and not path.startswith("../"), path)
            check(hashlib.sha256(read(path)).hexdigest() == sha, (rev, path))
            paths.add(path)
        check(paths, name)
        print(rev, folder, len(paths), hashlib.sha256(manifest).hexdigest())
        total += len(paths)
    print("verified entries", total)


def replayed():
    expected = {}
    for series in ("ancestral-control", "ancestral-groups"):
        for path in (here.parent / series / "runs").rglob("*.csv"):
            if path.name not in ("time.csv", "times.csv"):
                expected[str(path.relative_to(here.parent))] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
    lines = (here / "replay.txt").read_text().splitlines()
    check(
        len(lines) == 32 and dict(line.split() for line in lines) == expected, "replay"
    )
    print("unchanged forecasts", len(expected))


def mutants():
    for suite, count in suites.items():
        rows = records(suite)
        check(len(rows) == count + 2, suite)
        ids = [next(iter(r.values())) for r in rows]
        check(
            ids[0] == "baseline"
            and ids[-1] == "restored"
            and len(set(ids)) == len(ids),
            ids,
        )
        for i, r in enumerate(rows):
            check(r["tests"] == rows[0]["tests"] and int(r["tests"]) > 0, r)
            clean = i in (0, len(rows) - 1)
            expected = ("clean", "0", False) if clean else ("killed", "101", True)
            check((r["status"], r["exit"], bool(r["failed"])) == expected, r)
        print("rust", suite, count)
    print("killed", sum(suites.values()))
    audit = records("market-cutoffs")
    check(len(audit) == 6 and audit[0]["sha256"] == audit[-1]["sha256"], audit)
    check(
        all(
            int(r["rows_changed"]) > 0 and r["sha256"] != audit[0]["sha256"]
            for r in audit[1:-1]
        ),
        audit,
    )
    print("independent market enumerator", len(audit) - 2)
    for name, n in [("sources", 12), ("ties", 8)]:
        lines = (
            (here.parent / f"ancestral-{name}/checks.txt")
            .read_text()
            .lower()
            .splitlines()
        )
        check(sum(" killed" in line for line in lines) == n, lines)
        print("source checks", name, n)


def validate(rows):
    check(len(rows) == len(set(rows)), "duplicate")
    pending = {(t, n) for s, t, n, k in rows if s == "testall" and k == "ignored"}
    completed = {(t, n) for s, t, n, k in rows if s == "ignored" and k == "ok"}
    check(len(pending) == 2 and completed == pending, (pending, completed))
    counts = {}
    for s, t, n, k in rows:
        check(k == "ok" or (s == "testall" and k == "ignored"), (s, t, n, k))
        counts[s] = counts.get(s, 0) + int(k == "ok")
    check(counts == {"formulas": 803, "testall": 88, "ignored": 2}, counts)
    return counts


if __name__ == "__main__":
    if len(sys.argv) > 1:
        rows = [
            (s, *r)
            for s in ("formulas", "testall", "ignored")
            for r in parse(Path(sys.argv[1]) / (s + ".log"))
        ]
        validate(rows)
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow(["suite", "target", "test", "status"])
        out.writerows(rows)
    else:
        inputs()
        replayed()
        mutants()
        with (here / "tests.csv").open() as f:
            table = csv.reader(f)
            check(next(table) == ["suite", "target", "test", "status"], "header")
            counts = validate([tuple(r) for r in table])
            print(counts, "total", sum(counts.values()))
