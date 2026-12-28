"""Join the three decoded loadouts to the same entry/rank audit as the rotation guard.

Use --check for a read-only comparison. Only selected ranks are counted. The
filter can reject a combination even if its entries are accepted separately.
"""

import argparse
from collections import Counter
import subprocess

from fury_coverage import DOCS, ROOT, render, tables

PROFILES = ("Elkardia", "MID1", "MID2")
PATH = DOCS / "fury-profile-coverage.csv"


def inventory(catalog, selections):
    main, extra = catalog["fury-coverage.csv"], catalog["fury-coverage-extra.csv"]
    known = {(r["entry"], r["rank"]): r for r in main + extra}
    selected = {p: {} for p in PROFILES}
    guards = {}
    for line in selections.splitlines():
        p, entry, rank, guard = line.split()
        key = int(entry), int(rank)
        if p not in selected or key not in known or key[0] in selected[p]:
            raise ValueError(f"Unknown or duplicate selection {line}")
        selected[p][key[0]] = known[key]
        outside = known[key]["tree"] in {"Hero selector", "Omnium"}
        if guard not in ({"outside"} if outside else {"accepted", "blocked"}):
            raise ValueError(f"Invalid rotation guard {line}")
        guards[p, key[0]] = guard
    result = []
    for p, build in selected.items():
        (selector,) = [s for s in build.values() if s["tree"] == "Hero selector"]
        branch = {60: "slayer", 61: "thane"}[selector["hero"]]
        for s in sorted(
            build.values(), key=lambda row: (row["tree"], row["node"], row["entry"])
        ):
            if s["hero"] and s["hero"] != selector["hero"]:
                raise ValueError(f"Inactive hero tree for {p}")
            if s["tree"] == "Hero selector":
                continue
            status = (
                "outside"
                if s["tree"] == "Omnium"
                else (
                    "admitted"
                    if branch in s["rotation_admission"].split()
                    else "missing"
                )
            )
            guard = guards[p, s["entry"]]
            if status == "missing" and guard != "blocked":
                raise ValueError(f"Unexpected admission for {p} {s['entry']}")
            result.append(
                dict(
                    profile=p,
                    branch=branch,
                    tree=s["tree"],
                    node=s["node"],
                    entry=s["entry"],
                    rank=s["rank"],
                    name=s["name"],
                    individual_admission=status,
                    selected_guard=guard,
                    dps_evidence=s["dps_evidence"],
                )
            )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = subprocess.run(
        [
            "cargo",
            "run",
            "--quiet",
            "--offline",
            "--locked",
            "--example",
            "fury_profile_talents",
        ],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    records = inventory(tables(), data.stdout)
    if args.check:
        if PATH.read_bytes() != render(records):
            raise SystemExit(f"Out of date {PATH}")
    else:
        PATH.write_bytes(render(records))
    for profile in PROFILES:
        counts = Counter(
            r["individual_admission"] for r in records if r["profile"] == profile
        )
        conflicts = [
            r["entry"]
            for r in records
            if r["profile"] == profile
            and r["individual_admission"] == "admitted"
            and r["selected_guard"] == "blocked"
        ]
        print(profile, dict(counts), "combination blockers", conflicts)
