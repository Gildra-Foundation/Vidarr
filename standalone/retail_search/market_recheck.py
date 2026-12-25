"""Reprobe failed metadata and conflicting primary stat vectors, preserving build boundaries."""

import argparse
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path
from .hybrid_stats import actors
from .market_metadata import page_status
from .market_projection import attributes


def controls(root, cohort):
    summary = json.loads((root / (cohort + ".json")).read_bytes())
    passed = defaultdict(set)
    dropped = set()
    with (root / (cohort + ".txt")).open() as rows:
        for line in rows:
            _, name, key, _, *stats = line.split()
            if key in passed[name] or len(stats) != 10:
                raise ValueError("invalid projection row")
            passed[name].add(key)
            # Retest fixed stats suppressed by the actor as a separate control.
            if any(int(a) > int(b) for a, b in zip(stats[:3], stats[-3:], strict=True)):
                dropped.add((name, key))
    conflicts = set()
    with (root / (cohort + ".current")).open() as rows:
        for line in rows:
            name, key, *_ = line.split()
            if key not in passed[name] or (name, key) in conflicts:
                raise ValueError("unmatched projection discrepancy")
            conflicts.add((name, key))
    if set(passed) != set(summary["counts"]) or any(
        len(keys) != summary["counts"][name]["resolved"]
        for name, keys in passed.items()
    ):
        raise ValueError("incomplete projection input")
    return passed, dropped, conflicts


def recheck(root, source, target, build, out, select=False, sockets=False):
    specs = {slug: i for i, slug, *_ in actors()}
    totals = Counter()
    for cohort in ("combat", "items"):
        passed, dropped, conflicts = controls(root, cohort)
        for name, accepted in sorted(passed.items()):
            spec = specs[name.split(".")[1]]
            path = name + ".input.json"
            original = json.loads((source / path).read_bytes())
            rows = original["variants"]
            if not accepted <= {r["key"] for r in rows}:
                raise ValueError("catalog drift")

            def reason(key):
                if key not in accepted:
                    return "rejected"
                if (name, key) in conflicts:
                    return "conflict"
                if (name, key) in dropped:
                    return "filtered"
                return "control"

            sample = [r for r in rows if reason(r["key"]) != "control"]
            sample.insert(0, next(r for r in rows if reason(r["key"]) == "control"))
            raw = json.dumps(
                {**original, "variants": sample}, separators=(",", ":")
            ).encode()
            if select:
                (target / path).write_bytes(raw)
                continue
            if (target / path).read_bytes() != raw:
                raise ValueError("changed sample")
            probe = (
                "isolated-main-hand-v1"
                if original["spec"] == "frost-death-knight"
                else ""
            )

            def visit(request, row, status):
                group = reason(row["key"])
                totals[group + "." + status] += 1
                if status == "native_resolved":
                    print(
                        spec,
                        name,
                        row["key"],
                        request["change"]["slot"],
                        *attributes(row),
                        *([row["enhancements"]["socketBonusId"]] if sockets else []),
                        file=out,
                    )
                elif status == "native_error":
                    tuning = next(
                        (
                            m["value"]
                            for m in request["change"]["modifiers"]
                            if m["type"] == 28
                        ),
                        0,
                    )
                    totals["tuning_" + str(tuning)] += 1

            for i in range(0, len(sample), 64):
                page_status(
                    target / (name + ".pages") / f"{i:05d}.json",
                    sample[i : i + 64],
                    sha256(raw).hexdigest(),
                    build,
                    False,
                    probe,
                    visit,
                )
    return totals


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["select", "verify"])
    p.add_argument("root", type=Path)
    p.add_argument("source", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("--sockets", action="store_true")
    args = p.parse_args()
    if args.target.resolve() == args.source.resolve():
        raise ValueError("do not overwrite the source plans")
    args.target.mkdir(exist_ok=True)
    with args.binary.open("rb") as f:
        build = file_digest(f, "sha256").hexdigest()
    if args.stage == "select":
        recheck(args.root, args.source, args.target, build, None, True)
    else:
        dest = args.root / ("sockets.txt" if args.sockets else "retry.txt")
        tmp = dest.with_suffix(".tmp")
        with tmp.open("w") as out:
            totals = recheck(
                args.root, args.source, args.target, build, out, sockets=args.sockets
            )
        tmp.replace(dest)
        print(build, totals)
