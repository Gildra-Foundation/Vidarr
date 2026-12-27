"""Audit raw model errors separately from hybrid decisions on the seven M76 markets."""

import argparse
import json
from pathlib import Path
from statistics import mean

from .fury_benchmark import measure
from .fury_comparison import metrics, compare
from .fury_coverage import coverage
from .fury_report import write
from .fury_screen import offers


def audit(root, guarded):
    # Rebuild the guard without reading any combat scores. On either path
    # the complete command and the equipped baseline must be identical.
    bench = root / "m76/bench"
    reasons = coverage(
        root, offers(root / "m49/catalog", root / "m62/staged/rust.jsonl")
    )
    routed = json.loads((guarded / "fallback/reasons.json").read_bytes())
    if routed != {k: list(v) for k, v in reasons.items() if v}:
        raise ValueError("unaccounted item effects")
    seen = set()
    rows = 0
    with (bench / "hybrid/rank.jsonl").open() as rust, (
        bench / "native/rank.jsonl"
    ).open() as simc, (guarded / "rank.jsonl").open() as hybrid:
        for x, y, z in zip(
            map(json.loads, rust),
            map(json.loads, simc),
            map(json.loads, hybrid),
            strict=True,
        ):
            cmd = x[0]
            seen.add(cmd)
            rows += 1
            if x[:2] != y[:2] or z != (y if reasons[cmd] else x):
                raise ValueError(f"inconsistent route or score: {cmd}")
    if set(reasons) != seen or rows != 17421:
        raise ValueError("incomplete replay")


def report(root, docs):
    bench = root / "m76/bench"
    guarded = root / "m77/guarded"
    audit(root, guarded)
    raw = list(metrics(bench / "hybrid", bench / "native"))
    write(docs / "fury-slots-m76.csv", raw)
    for entry in raw:
        if entry["slot"] in ("ALL", "FINALISTS"):
            print(entry)
    for prefix, folder in (("m76", bench / "hybrid"), ("m77", guarded)):
        rows = list(compare(folder, bench / "native"))
        write(docs / f"fury-decisions-{prefix}.csv", rows)
        print(
            prefix,
            "hits",
            sum(r["hit"] for r in rows),
            "mean_overlap",
            mean(r["overlap"] for r in rows),
        )
    with (bench / "times.jsonl").open() as f:
        times = list(map(json.loads, f))
    times.append(json.loads((root / "m77/guarded.json").read_bytes()))
    if [t["mode"] for t in times] != ["hybrid", "native", "guarded"] or len(
        {t["workers"] for t in times}
    ) != 1:
        raise ValueError("inconsistent benchmark")
    write(docs / "fury-times-m77.csv", times)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "docs"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--measure", action="store_true")
    args = p.parse_args()
    if args.measure:
        out = args.root / "m77"
        out.mkdir(exist_ok=True)
        record = measure("guarded", args.root, out, args.exe, 6)
        (out / "guarded.json").write_text(json.dumps(record) + "\n")
    report(args.root, args.docs)
