"""Reconcile Fury's seven M42 markets with M57 legal slots and single upgrades."""

import argparse
import csv
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "docs/gildra-engine"


def controls(name):
    result = {}
    with (REPORTS / name).open(newline="") as src:
        for record in csv.DictReader(src):
            if record["spec"] != "fury-warrior":
                continue
            key = record["snapshot"], int(record["realm"])
            if key in result:
                raise ValueError(f"duplicate control {key}")
            result[key] = record
    return result


def breakdown(groups):
    return "|".join(f"{key}={n}" for key, n in sorted(groups.items()))


def reconcile(rows, catalog, trials):
    """Lot exclusions are disjoint. Enhancement gaps can overlap per variant."""
    remaining = set(catalog)
    if not remaining or remaining != set(trials):
        raise ValueError("inconsistent control markets")
    for row in rows:
        key = row["snapshot"], row["realm"]
        if key not in remaining:
            raise ValueError(f"unknown or duplicate market {key}")
        remaining.remove(key)
        m42 = catalog[key]
        m57 = trials[key]
        exclusions = row["exclusions"]
        rejected = sum(n for k, n in exclusions.items() if k.startswith("rejected."))
        pending = sum(n for k, n in exclusions.items() if k.startswith("pending."))
        fallback = sum(n for k, n in exclusions.items() if k.startswith("native."))
        other = (
            row["total"]
            - row["battlePets"]
            - row["bidOnly"]
            - row["over_budget"]
            - row["gear_lots"]
        )
        if (
            other < 0
            or sum(exclusions.values()) != rejected + pending + fallback
            or row["gear_lots"] != row["eligible"] + rejected + pending
            or row["eligible"] != row["usable"] + fallback
            or row["gear_lots"] != int(m42["gear_lots"])
            or row["eligible"] != int(m42["eligible_lots"])
            or rejected != int(m42["rejected_lots"])
            or pending != int(m42["unverified_lots"])
            or fallback != int(m57["fallback"])
            or row["usable"] != int(m57["usable"])
            or row["slot_lots"] != int(m57["legal"])
        ):
            raise ValueError(f"lot imbalance {key}")
        if row["slots"] != 16 or not (
            0 < row["variants"] <= row["slot_variants"] <= row["slot_lots"]
        ):
            raise ValueError(f"slot coverage drift {key}")
        for kind in ("gem", "enchant"):
            hosts = row[kind + "_hosts"]
            choices = row[kind + "_choices"]
            ids = row[kind + "_ids"]
            if not (
                0 <= hosts <= min(row["variants"], choices)
                and 0 <= ids <= choices
                and bool(choices) == bool(hosts) == bool(ids)
            ):
                raise ValueError(f"invalid {kind} coverage {key}")
        yield {
            **row,
            "non_gear": other,
            "rejected": rejected,
            "pending": pending,
            "pending_fields": m42["unverified_fields"],
            "fallback": fallback,
            "exclusions": breakdown(exclusions),
            "gaps": breakdown(row["gaps"]),
        }
    if remaining:
        raise ValueError(f"missing markets {sorted(remaining)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", type=Path, help="M49 catalogue directory")
    parser.add_argument("trials", type=Path, help="M57 rust.jsonl or native.jsonl")
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--enhancements", type=Path, help="optional JSONL of single-consumable choices"
    )
    args = parser.parse_args()
    command = [
        "node",
        "--experimental-transform-types",
        "--no-warnings",
        "--import",
        "./tests/auction/resolve.mjs",
        "scripts/replay-auction-fury-intake.mjs",
        args.pages.resolve(),
        args.trials.resolve(),
    ]
    with TemporaryDirectory(
        dir=args.enhancements.parent if args.enhancements else None
    ) as temp:
        output = Path(temp).resolve() / "choices.jsonl"
        if args.enhancements:
            command.append(output)
        result = subprocess.run(
            command,
            cwd=ROOT / "apps/web",
            check=True,
            stdout=subprocess.PIPE,
            text=True,
        )
        rows = list(
            reconcile(
                map(json.loads, result.stdout.splitlines()),
                controls("market-role-m42.csv"),
                controls("market-trials-m57.csv"),
            )
        )
        if args.enhancements:
            with output.open("rb") as stream:
                count = sum(1 for _ in stream)
            if count != sum(r["gem_choices"] + r["enchant_choices"] for r in rows):
                raise ValueError("incomplete enhancements stream")
            output.replace(args.enhancements)
        with args.report.open("w", newline="") as dst:
            writer = csv.DictWriter(dst, fieldnames=rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
