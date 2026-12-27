"""Reproduce the observed behavior of Umbric's Channeling Focus at level 81."""

import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from .fury81_combat import SEED, args
from .fury81_hybrid import accepts, calculate
from .fury81_probe import PROFILE
from .fury81_rotation import validate
from .fury81_stats import reference, encode
from .fury81_thane import TRIALS, native
from .fury81_thane_finalists import batch
from .fury_build import Native
from .fury_report import write

RATINGS = {"crit", "haste", "mastery", "versatility"}


def events(log):
    if not re.search(
        r"proc_looming_darkness_1253327_rppm base=2\.000 coeff=1\.000 .*scales=0 blp=enabled",
        log,
    ):
        raise ValueError("unexpected RPPM settings")
    active = re.findall(
        r"^([0-9.]+) Player 'Fury81' gains Buff 'looming_darkness' \(1253325\) \(stacks=1\)",
        log,
        re.M,
    )
    if not active:
        raise ValueError("no proc events")
    for time in active:
        found = re.findall(
            rf"^{re.escape(time)} Fury81 gains 1\.00 (\w+)_rating \(temporary\)$",
            log,
            re.M,
        )
        if len(found) != 4 or set(found) != RATINGS:
            raise ValueError("unexpected rating allocation")
    return active


def run(root, exe, out):
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    with TemporaryDirectory() as work:
        subprocess.run(
            [binary, PROFILE, *args(0, SEED), "debug=1", "output=debug.txt"],
            cwd=work,
            check=True,
            timeout=60,
            capture_output=True,
        )
        validate(json.loads((Path(work) / "report.json").read_bytes()))
        print(
            "all four +1 ratings verified at",
            events((Path(work) / "debug.txt").read_text()),
        )
    actor = native(binary, None)
    (b,) = [r for r in actor["buffs"] if r["name"] == "looming_darkness"]
    gear, _ = reference(binary, (), "bare")
    if (
        not accepts(gear)
        or b["spell"] != 1253325
        or b["item"] != {"id": 251883, "ilevel": 133}
    ):
        raise ValueError("changed trinket")
    inputs = {(): encode(gear, "full")}
    on = calculate(exe, inputs, TRIALS, SEED)[()]
    off = batch(exe, inputs, TRIALS, SEED)[()]
    rows = []
    dps = actor["collected_data"]["dps"]
    for engine, value, error, procs, uptime in (
        (
            "SimC",
            dps["mean"],
            dps["mean_std_dev"],
            b["start_count"] + b.get("refresh_count", 0),
            b["uptime"],
        ),
        ("Rust", on["dps"], on["se"], on["procs"], on["active_ms"] / 1200),
        ("Rust_no_proc", off["dps"], off["se"], 0, 0),
    ):
        rows.append(
            dict(
                engine=engine,
                trials=TRIALS,
                seed=SEED,
                dps=round(value, 5),
                se=round(error, 5),
                procs=round(procs, 5),
                uptime_pct=round(uptime, 5),
            )
        )
    out.mkdir(exist_ok=True, parents=True)
    write(out / "fury81-darkness-m105.csv", rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("root", "exe", "out"):
        p.add_argument(key, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
