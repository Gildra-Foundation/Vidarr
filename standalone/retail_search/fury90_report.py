"""Pair native and Rust ablations of Ancestral Call and Focus of Ulatek."""

import argparse
import csv
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .fury90_combat import control, line
from .fury_report import write

N = 2000


def measure(exe, actor, lines, skip, workers):
    proc = subprocess.run(
        [
            exe,
            str(workers),
            str(N),
            "171301",
            "--native",
            "120",
            "--effect-counts",
            "--bloodlust-ms",
            "0",
            "--raid",
            "combined,skyfury",
            *(["--skip-call"] if skip else []),
            "--provisions",
            "--market-effects",
            actor,
        ],
        input="".join(lines),
        text=True,
        check=True,
        stdout=subprocess.PIPE,
    )
    for row in proc.stdout.splitlines():
        dps, se, n, starts, refreshes, uptime, *calls = map(float, row.split())
        if not (
            0 < se < dps < float("inf")
            and n == N
            and len(calls) == 4
            and sum(calls) == (0 if skip else N)
            and 0 <= uptime <= 100
        ):
            raise ValueError("invalid combat sample")
        yield dict(
            rust=dps,
            rust_se=se,
            starts=starts,
            refreshes=refreshes,
            uptime_pct=uptime,
            **dict(zip(("crit", "haste", "mastery", "vers"), map(int, calls)))
        )


def run(exe, docs, workers):
    with (docs / "fury90-keeper-simc-m81.csv").open() as f:
        keeper = {(r["ratings"], r["case"]): r for r in csv.DictReader(f)}
    with (docs / "fury90-maghar-simc-m81.csv").open() as f:
        call = {r["case"]: r for r in csv.DictReader(f)}
    controls = {}
    for cohort in ("default", "armory"):
        profile, gear = control(armory=cohort == "armory")
        controls[cohort, "both"] = line(gear, {})
        controls[cohort, "no_keeper"] = line(gear, {}, keeper=False)
        controls[cohort, "no_call"] = line(gear, {})
    samples = {}
    with TemporaryDirectory() as folder:
        actor = Path(folder) / "archive.simc"
        actor.write_text(profile)
        for skip in [False, True]:
            batch = {k: v for k, v in controls.items() if (k[1] == "no_call") == skip}
            samples.update(
                zip(
                    batch,
                    measure(exe, actor, batch.values(), skip, workers),
                    strict=True,
                )
            )
    data = []
    for (cohort, mode), s in samples.items():
        key = "" if cohort == "default" else "armory_"
        base = keeper[cohort, "base"]
        other = call[key + "on"]
        ref = {
            "both": base,
            "no_keeper": keeper[cohort, "off"],
            "no_call": call[key + "off"],
        }[mode]
        if abs(float(base["dps"]) - float(other["dps"])) > 0.001 or any(
            (int(x["fights"]), int(x["seed"])) != (N, 301901)
            for x in (ref, other, base)
        ):
            raise ValueError("inconsistent native cohort")
        native = float(ref["dps"])
        if mode != "no_call":
            expected = {"mastery", "haste" if cohort == "armory" else "crit"}
            if {k for k in ("crit", "haste", "mastery", "vers") if s[k]} != expected:
                raise ValueError("incorrect Ancestral Call ratings")
        error = 100 * (s["rust"] / native - 1)
        gain = 100 * (
            samples[cohort, "both"]["rust"] / s["rust"] - float(base["dps"]) / native
        )
        data.append(
            dict(
                ratings=cohort,
                mode=mode,
                **{k: round(v, 5) for k, v in s.items()},
                simc=round(native, 4),
                simc_se=round(float(ref["se"]), 4),
                dps_error_pct=round(error, 6),
                effect_error_pp=round(gain, 6)
            )
        )
    write(docs / "fury90-rust-m81.csv", data)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("exe", "docs"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=3)
    run(**vars(p.parse_args()))
