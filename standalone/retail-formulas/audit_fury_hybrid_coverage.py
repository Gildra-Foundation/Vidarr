"""Join frozen variable-clock rank experiments to the exact active Fury ranks.

This offline audit never enters ranking or character preparation. The historical
stationary admission columns do not describe the variable-clock solver.
"""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
from math import isclose, isfinite
from pathlib import Path

DOCS = Path(__file__).resolve().parents[2] / "docs/gildra-engine"
HYBRID = DOCS / "fury-rotation/hybrid"
REPORT = HYBRID / "coverage/ranks.tsv"
PROFILES = {
    "Elkardia": ("thane", "Mountain Thane", 70, 510071),
    "MID1": ("slayer", "Slayer", 75, 510061),
    "MID2": ("slayer", "Slayer", 75, 510061),
}
SOURCES = {
    "talents": (
        DOCS / "fury-coverage.csv",
        "91efe1a410677873675115604d81141ddb33ed3f4c8ddf8bc7f5730017dafa72",
    ),
    "profiles": (
        DOCS / "fury-profile-coverage.csv",
        "64aa916a9093434b93d2494520dcb43b7fc497495b4ec3dabc9e51ce5bd9ff09",
    ),
    "thane": (
        HYBRID / "thane-thunder/catalog.tsv",
        "28a66fc8d672294e7e0c5999832453c55a954911730ed0ef709d4587e83e66d3",
    ),
    "slayer": (
        HYBRID / "slayer-choices/catalog.tsv",
        "d4f855da4f0580da41995087fd511883cc3d271edf3e10bb2e4e7ab27f235857",
    ),
}
LABELS = "tree node entry rank name".split()
BASE = (0, 0)


def require(ok, context):
    if not ok:
        raise ValueError(context)


def archive(path, digest):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, f"archive changed: {path}")
    reader = csv.DictReader(
        io.StringIO(data.decode()),
        delimiter="\t" if path.suffix == ".tsv" else ",",
        strict=True,
    )
    records = list(reader)
    require(all(None not in row and None not in row.values() for row in records), path)
    return records


def inputs():
    return {name: archive(*source) for name, source in SOURCES.items()}


def key(row):
    return int(row["entry"]), int(row["rank"])


def by_rank(rows):
    result = {key(r): r for r in rows}
    require(len(rows) == len(result), "duplicate entry and rank")
    return result


def substitution(talents, selected, new):
    # Independently reconstruct the edits in examples/support/catalog.rs.
    entry = new[0]
    meta = talents[new]
    removed = []
    for old in selected:
        other = talents[old]
        if old[0] == entry or (
            meta["kind"] == "choice" and other["node"] == meta["node"]
        ):
            removed.append(old)
    require(len(removed) <= 1, new)
    if new == (137003, 1):
        # The last tier requires BOTH points in the middle tier.
        require(
            removed == [(137003, 2)]
            and (137002, 1) in selected
            and (137004, 1) in selected,
            new,
        )
        removed.append((137002, 1))
        case = "linked_rank"
    elif not removed:
        case = "add"
    elif removed[0][0] == entry:
        case = "rank"
    else:
        case = "choice"
    return (
        case,
        ",".join(f"{e}@{r}" for e, r in removed),
        len(selected) + 1 - len(removed),
    )


def validate_estimate(row, base, seed, branch):
    identity = (row["profile"], key(row))
    require((int(row["groups"]), int(row["seed"])) == (1024, seed), identity)
    if branch == "thane":
        require(row["status"] == "ok", identity)
    components = ("lightning",) if branch == "thane" else ("blade", "unhinged")
    values = [
        float(row[k]) for k in ("dps", "se", "gain_se_pp", "rampages", *components)
    ]
    require(all(isfinite(v) and v >= 0 for v in values) and values[0] > 0, identity)
    dps, se, paired = values[:3]
    ref = float(base["dps"])
    ratio = dps / ref
    gain = float(row["gain_pct"])
    require(isclose(gain, 100 * (ratio - 1), abs_tol=1e-10, rel_tol=0), identity)
    require((gain == 0) == (dps == ref), identity)
    # A paired standard error must be possible for some correlation in [-1,1].
    a, b = 100 * se / ref, 100 * ratio * float(base["se"]) / ref
    require(abs(a - b) - 1e-10 <= paired <= a + b + 1e-10, identity)


def observations(data, talents, profile):
    branch, hero, n, seed = PROFILES[profile]
    selected = by_rank([r for r in data["profiles"] if r["profile"] == profile])
    outside = {k for k, r in selected.items() if r["tree"] == "Omnium"}
    runes = {(e, 1) for e in [136822, 136823, 136817, 136818, 136814]}
    require(outside == (runes if profile == "MID2" else set()), profile)
    for k in outside:
        del selected[k]
    allowed = {k for k, t in talents.items() if t["tree"] in {"Warrior", "Fury", hero}}
    require(
        selected.keys() <= allowed
        and len({k[0] for k in selected}) == len(selected) == n,
        profile,
    )
    for k, r in selected.items():
        require(r["branch"] == branch and all(r[c] == talents[k][c] for c in LABELS), k)
    choices = [talents[k]["node"] for k in selected if talents[k]["kind"] == "choice"]
    require(len(choices) == len(set(choices)), profile)

    runs = by_rank([r for r in data[branch] if r["profile"] == profile])
    require(
        runs.keys() == (allowed - selected.keys()) | {BASE},
        f"missing or extra probe for {profile}",
    )
    base = runs[BASE]
    require(
        base["name"] == "Base"
        and not base["removed"]
        and int(base["entries"]) == n
        and float(base["gain_se_pp"]) == 0,
        profile,
    )
    validate_estimate(base, base, seed, branch)
    result = {
        k: ("base" if k in selected else "outside", "-", "-", "-", "-") for k in talents
    }
    for k, row in runs.items():
        if k == BASE:
            continue
        case, removed, count = substitution(talents, selected, k)
        require(
            row["name"] == talents[k]["name"]
            and row["removed"] == removed
            and int(row["entries"]) == count,
            (profile, k),
        )
        validate_estimate(row, base, seed, branch)
        observed = "zero" if float(row["gain_pct"]) == 0 else "changed"
        result[k] = case, removed or "-", observed, row["gain_pct"], row["gain_se_pp"]
    return result


def audit(data):
    talents = by_rank(data["talents"])
    require(
        Counter(t["tree"] for t in talents.values())
        == {"Warrior": 49, "Fury": 48, "Slayer": 17, "Mountain Thane": 18},
        "inventory",
    )
    require(
        len({e for e, _ in talents}) == 122
        and talents.keys()
        == {
            (entry, rank)
            for (entry, _), t in talents.items()
            for rank in range(1, int(t["max_rank"]) + 1)
        },
        "ranks",
    )
    for source in ("profiles", "thane", "slayer"):
        expected = {
            p for p, fields in PROFILES.items() if source in ("profiles", fields[0])
        }
        require({r["profile"] for r in data[source]} == expected, source)
    cases = {p: observations(data, talents, p) for p in PROFILES}
    rows = []
    for k, t in talents.items():
        row = {c: t[c] for c in LABELS}
        row["probe_profiles"] = sum(m[k][2] != "-" for m in cases.values())
        for p, m in cases.items():
            cols = ("case", "removed", "observed", "gain_pct", "gain_se_pp")
            row.update(zip((f"{p}_{c}" for c in cols), m[k], strict=True))
        rows.append(row)
    return rows


def render(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf, fieldnames=rows[0].keys(), delimiter="\t", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()
    records = audit(inputs())
    content = render(records)
    if args.write:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_bytes(content)
    else:
        require(REPORT.read_bytes() == content, f"out of date: {REPORT}")
    print(
        "ranks", len(records), "probed", sum(r["probe_profiles"] > 0 for r in records)
    )
    for p in PROFILES:
        print(
            p,
            dict(Counter(r[p + "_case"] for r in records)),
            dict(Counter(r[p + "_observed"] for r in records)),
        )
