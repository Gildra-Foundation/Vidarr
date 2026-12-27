"""Pair Skyfury mastery, bonus swings and full-raid Fury gear responses."""

import argparse
import csv
import subprocess
from pathlib import Path
from statistics import mean

from .fury_passive_report import inputs, controls, compare
from .fury_lust_reference import N, SEED
from .fury_report import write
from .fury_slot_combat import profile

SKY = {
    "off": "combined",
    "mastery": "combined,skyfury_mastery",
    "proc": "combined,skyfury_proc",
    "both": "combined,skyfury",
}
COUNTS = ("mh_procs", "mh_swings", "oh_procs", "oh_swings")


def measure(exe, actor, lines, workers, raid, extra=()):
    proc = subprocess.run(
        [
            exe,
            str(workers),
            str(N),
            "171301",
            "--native",
            "120",
            "--sky-counts",
            "--bloodlust-ms",
            "0",
            "--raid",
            raid,
            *extra,
            "--market-effects",
            actor,
        ],
        input="".join(lines),
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    for line, row in zip(lines, proc.stdout.splitlines(), strict=True):
        dps, se, n, *counts = map(float, row.split())
        if (
            len(counts) != 4
            or n != N
            or not 0 < dps < float("inf")
            or not 0 <= se < dps
        ):
            raise ValueError(f"invalid Skyfury control {line}")
        yield dps, se, counts


def run(root, exe, docs, workers):
    actor = root / "m74/actor.simc"
    actor.parent.mkdir(exist_ok=True)
    actor.write_text(profile())
    rows = list(inputs(root))
    native = controls(
        docs / "fury-passive-simc-m73.csv", {c["case"]: c for c, _ in rows}
    )
    with (docs / "fury-sky-simc-m74.csv").open() as f:
        ref = {r["sky"]: r for r in csv.DictReader(f) if r["mode"] == "raid"}
    sample = {}
    report = []
    for mode, raid in SKY.items():
        group = rows if mode in ("off", "both") else rows[:1]
        r = ref[mode]
        if (int(r["n"]), int(r["seed"])) != (N, SEED):
            raise ValueError("unexpected control depth")
        for (c, _), (dps, se, counts) in zip(
            group,
            measure(exe, actor, [line for _, line in group], workers, raid),
            strict=True,
        ):
            if mode in ("off", "both"):
                sample[c["case"], "combined" if mode == "off" else "raid"] = dps
            if c["case"] == "base":
                entry = dict(
                    sky=mode,
                    rust=round(dps, 3),
                    se=round(se, 3),
                    simc=round(float(r["dps"]), 3),
                )
                for label, x in zip(COUNTS, counts, strict=True):
                    entry[label] = x
                    entry[label + "_simc"] = r[label]
                report.append(entry)
    gear = list(compare(sample, native, "combined"))
    write(docs / "fury-sky-rust-m74.csv", report)
    write(docs / "fury-raid-rust-m74.csv", gear)
    print(
        "gain_mae_pp",
        mean(
            abs(r["gain_error_pp"])
            for r in gear
            if r["mode"] == "raid" and r["case"] != "base"
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "docs"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=4)
    run(**vars(p.parse_args()))
