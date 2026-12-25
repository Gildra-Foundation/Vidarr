"""Export validated native primary attributes. Keep build-specific gaps explicit."""

import argparse
from collections import Counter
import csv
from hashlib import file_digest
import json
from pathlib import Path
from .hybrid_stats import actors
from .market_metadata import COVERAGE, reconcile, scope_rows

NAMES = ("strength", "agility", "intellect", "agiint", "stragi", "strint", "stragiint")


def attributes(row):
    applied = row.get("appliedStatsV1")
    if applied is None or len(applied) != 46:
        raise ValueError("missing native applied stats")
    raw = [row["stats"].get(k, 0) for k in NAMES]
    values = raw + [applied[i] for i in (0, 1, 3)]
    if any(
        type(x) not in (int, float) or not 0 <= x <= 4294967295 or int(x) != x
        for x in values
    ):
        raise ValueError("invalid native attributes")
    return tuple(map(int, values))


def socket_id(row):
    info = row["enhancements"]
    value = info.get("socketBonusId")
    if (
        info.get("status") != "verified"
        or type(value) is not int
        or not 0 <= value <= 4294967295
    ):
        raise ValueError("unverified socket bonus")
    return value


def export(root, binary, scope, out, sockets=False):
    with binary.open("rb") as f:
        build = file_digest(f, "sha256").hexdigest()
    specs = {slug: i for i, slug, *_ in actors()}
    counts = {}

    def profile(key, plan):
        spec = specs[plan["spec"]]
        summary = counts[key] = Counter()

        def visit(request, row, status):
            if status == "native_resolved":
                values = attributes(row)
                print(
                    spec,
                    key,
                    request["key"],
                    request["change"]["slot"],
                    *values,
                    *([socket_id(row)] if sockets else []),
                    file=out,
                )
                summary["resolved"] += 1
                if any(values[3:7]):
                    summary["hybrid"] += 1
            else:
                if status == "native_error":
                    tuning = next(
                        (
                            m["value"]
                            for m in request["change"]["modifiers"]
                            if m["type"] == 28
                        ),
                        0,
                    )
                    status = f"{row['error']}_tuning_{tuning}"
                summary[status] += 1
            summary["lots"] += sum(n for _, n in request["lots"])
            summary["requests"] += 1

        return visit

    with COVERAGE.open() as f:
        result = reconcile(
            root, build, scope_rows(csv.DictReader(f), scope), visitor=profile
        )
    if len(result) != {"combat": 76, "items": 4, "all": 80}[scope]:
        raise ValueError("incomplete coverage")
    return dict(build=build, counts=counts)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("scope", choices=["combat", "items", "all"])
    p.add_argument("output", type=Path)
    p.add_argument("--sockets", action="store_true")
    args = p.parse_args()
    tmp = args.output.with_suffix(".tmp")
    with tmp.open("w") as f:
        report = export(args.root, args.binary, args.scope, f, args.sockets)
    tmp.replace(args.output)
    args.output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    print(sum(report["counts"].values(), Counter()))
