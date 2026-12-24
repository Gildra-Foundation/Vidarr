"""Reproduce the native single-target shot clock, including queued casts."""

from decimal import Decimal
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
from marks_batch import (
    profile,
    SENTINEL,
    RAPID,
    CHANNELS,
    BUILDS,
    EXTRA,
    LOCK,
    TRUESHOT,
)
from marks_reference import HIT, SPEND


def trace(sim, build, haste, yards, seconds):
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "fight.json"
        log = subprocess.check_output(
            [
                sim,
                *profile(build),
                f"gear_haste_rating={haste}",
                f"max_time={seconds}",
                f"distance={yards}",
                *(["channel_lag=0"] if build in CHANNELS else []),
                "debug=1",
                f"json2={report}",
            ],
            text=True,
        )
        doc = json.loads(report.read_text())
    p = doc["sim"]["players"][0]
    hits = HIT.findall(log)
    if (
        doc["git_revision"] != "18428cd"
        or p["talents"] != BUILDS[build]
        or abs(
            sum(float(x[2]) for x in hits) / seconds
            - p["collected_data"]["dps"]["mean"]
        )
        > 1e-4
    ):
        raise ValueError("Invalid trace")
    events = []
    for t, spell, amount, _ in hits:
        if spell in ("257044", "288613") and float(amount) == 0:
            continue
        events.append((int(Decimal(t) * 1000), spell))
    # Aimed Shot completion and instant Arcane Shot may share a timestamp.
    balances = {}
    for t, cost, focus in SPEND.findall(log):
        if float(cost) not in (16, 35) and not (build in LOCK and float(cost) == 0):
            raise ValueError(cost)
        balances[int(Decimal(t) * 1000)] = focus
    events.extend((t, "f" + f) for t, f in balances.items())
    outcomes = []
    if build in LOCK:
        procs = {
            int(Decimal(t) * 1000)
            for t in re.findall(
                r"^([0-9.]+) Player 'Marks' gains Buff 'lock_and_load'", log, re.M
            )
        }
        autos = [t for t, spell in events if spell == "75"]
        if not procs.issubset(autos):
            raise ValueError("Proc without auto impact")
        outcomes = ["".join("1" if t in procs else "0" for t in autos)]
    print(
        BUILDS[build],
        haste,
        yards,
        seconds,
        *outcomes,
        *(f"{t}/{code}" for t, code in sorted(events)),
    )


if __name__ == "__main__":
    for build in (
        TRUESHOT
        if "--trueshot" in sys.argv
        else (
            (LOCK.keys() - TRUESHOT.keys())
            if "--lock" in sys.argv
            else (
                EXTRA
                if "--extra" in sys.argv
                else RAPID if "--rapid" in sys.argv else SENTINEL
            )
        )
    ):
        for case in [(1050, 40, 120), (145, 5, 45), (845, 28, 90), (1870, 35, 180)]:
            trace(sys.argv[1], build, *case)
