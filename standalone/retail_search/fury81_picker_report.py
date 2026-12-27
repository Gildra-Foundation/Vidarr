"""Audit a pair of freshly completed auction runs, never archived M81 DPS."""

import argparse
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from .fury81_combat import SEED, SEED_SCREEN
from .fury81_picker import shortlist
from .fury81_screen import commands, N, plans
from .fury81_thane import TRIALS
from .fury81_thane_union import order
from .fury_report import write

STEM = "fury81-picker-m105"


def read_scores(path, keys, n, seed):
    data = {}
    for line in path.read_bytes().splitlines():
        row = json.loads(line)
        key = tuple(row["commands"])
        if key in data:
            raise ValueError("duplicate score")
        if "native_required" not in row:
            if (
                (row["n"], row["seed"]) != (n, seed)
                or not 0 < row["dps"] < float("inf")
                or not 0 <= row["se"] < float("inf")
            ):
                raise ValueError("invalid score")
        elif n != N or not row["native_required"]:
            raise ValueError("missing native confirmation")
        data[key] = row
    if data.keys() != keys:
        raise ValueError("unscored receipt")
    return data


def load(folder, mode):
    markets = plans(folder)
    jobs = {commands(r) for m in markets for r in m["rows"]}
    short = read_scores(folder / "screen.jsonl", jobs, N, SEED_SCREEN)
    forced = {k for k, row in short.items() if "native_required" in row}
    for key in forced:
        del short[key]
    picks, chosen = shortlist(markets, short, forced)
    controls = read_scores(folder / "confirmed.jsonl", chosen | {()}, TRIALS, SEED)
    measure = json.loads((folder / "measurement.json").read_bytes())
    # Initial runs logged the stage as 'receipts' before recording its count.
    if "make_receipts" not in measure:
        (duration,) = (
            float(s.split()[1])
            for s in folder.with_suffix(".log").read_text().splitlines()
            if s.startswith("receipts ")
        )
        measure["make_receipts"] = duration
    if (
        measure["mode"] != mode
        or measure["distinct"] != len(jobs)
        or measure["receipts"] != sum(len(m["rows"]) for m in markets)
        or measure["native_extra"] != len(forced)
        or measure["confirmed"] != len(controls)
        or (mode == "native" and forced)
    ):
        raise ValueError("inconsistent run settings")
    fields = (
        "archives",
        "metadata",
        "equipped",
        "make_receipts",
        "screen",
        "confirm",
        "total_s",
        "cpu_s",
    )
    timing = dict(
        mode=mode,
        receipts=measure["receipts"],
        screened=len(short),
        forced=len(forced),
        confirmed=len(controls),
        **{field: round(measure[field], 4) for field in fields},
        peak_mib=round(measure["peak_rss"] / 2**20, 2)
    )
    return picks, controls, short, timing


def compare(m1, m2, controls):
    rows = []
    for (a, native, _), (b, hybrid, ranked) in zip(m1, m2, strict=True):
        if a != b:
            raise ValueError("markets differ")
        merged = native | hybrid
        best, runner = order(merged, controls)[:2]
        native_winner = order(native, controls)[0]
        hybrid_winner = order(hybrid, controls)[0]

        def loss(key):
            return round(
                100
                * (controls[best]["dps"] - controls[key]["dps"])
                / controls[()]["dps"],
                6,
            )

        rows.append(
            dict(
                snapshot=a["snapshot"],
                realm=a["realm"],
                receipts=len(a["rows"]),
                overlap=len(native.keys() & hybrid.keys()) - 1,
                union=len(merged) - 1,
                rank=ranked.index(best) + 1 if best in ranked else 0,
                hybrid_wins=int(best == hybrid_winner),
                native_wins=int(best == native_winner),
                native_loss_pp=loss(native_winner),
                hybrid_loss_pp=loss(hybrid_winner),
                copper=merged[best]["cost"],
                dps=round(controls[best]["dps"], 4),
                gap=round(controls[best]["dps"] - controls[runner]["dps"], 4),
                gain_pp=round(
                    100 * (controls[best]["dps"] / controls[()]["dps"] - 1), 6
                ),
                receipt=(
                    sha256(
                        json.dumps(merged[best], sort_keys=True).encode()
                    ).hexdigest()
                    if best
                    else "owned"
                ),
            )
        )
    return rows


def errors(controls, rust):
    rows = []
    for key, ref in sorted(controls.items()):
        if key not in rust:
            continue
        model = rust[key]
        gain = 100 * (ref["dps"] / controls[()]["dps"] - 1)
        estimate = 100 * (model["dps"] / rust[()]["dps"] - 1)
        rows.append(
            dict(
                command=(
                    sha256(json.dumps(key, separators=(",", ":")).encode()).hexdigest()
                    if key
                    else "owned"
                ),
                slots="+".join(s.split("=")[0] for s in key),
                simc=round(ref["dps"], 4),
                simc_se=round(ref["se"], 4),
                simc_gain_pp=round(gain, 6),
                rust_n=model["n"],
                rust=round(model["dps"], 4),
                rust_se=round(model["se"], 4),
                dps_error_pct=round(100 * (model["dps"] / ref["dps"] - 1), 6),
                gain_error_pp=round(estimate - gain, 6),
                procs=round(model["procs"], 5),
                uptime_pct=round(model["active_ms"] / 1200, 5),
            )
        )
    return rows


def run(native, hybrid, out):
    left, a, _, t1 = load(native, "native")
    right, b, rust, t2 = load(hybrid, "hybrid")
    if any(a[k] != b[k] for k in a.keys() & b.keys()):
        raise ValueError("different native measurement of shared finalist")
    ref = a | b
    out.mkdir(exist_ok=True, parents=True)
    write(out / (STEM + "-timing.csv"), [t1, t2])
    write(out / (STEM + "-markets.csv"), compare(left, right, ref))
    if rust:
        base = json.loads((hybrid / "rust-owned.json").read_bytes())
        if (
            (base["seed"], base["n"]) != (SEED, TRIALS)
            or not isfinite(base["dps"])
            or base["dps"] <= 0
        ):
            raise ValueError("incorrect Rust baseline")
        write(out / (STEM + "-errors.csv"), errors(ref, {(): base, **rust}))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("native", "hybrid", "out"):
        p.add_argument(key, type=Path)
    run(**vars(p.parse_args()))
