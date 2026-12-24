"""Measure every target and hand of a single unbuffed Bladestorm in Live."""

import csv
from pathlib import Path
import re
import subprocess
import sys
from demise_reference import actions
from source import REVISION, BUILD


def trace(sim, count):
    args = [
        s
        for s in Path("tests/rage.simc").read_text().splitlines()
        if not s.startswith(("actions", "spec_talents"))
    ]
    args.extend(s for s in actions(15) if "talents=" in s)
    result = subprocess.run(
        [
            sim,
            *args,
            f"desired_targets={count}",
            "max_time=4.5",
            "actions=bladestorm",
            "actions+=/wait,sec=1",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    log = result.stdout
    if BUILD + " Live" not in log or f"git build HEAD {REVISION}" not in log:
        raise ValueError("Wrong Live build")
    hits = re.findall(
        r"^([0-9.]+) Player 'Probe' Action 'bladestorm_(mh|oh)' \(\d+\) hits Enemy '([^']+)' for ([0-9.]+) physical damage \((hit|crit)\)",
        log,
        re.M,
    )
    if len(hits) != count * 10:
        raise ValueError((count, len(hits)))
    gain = re.findall(
        r"^([0-9.]+) Probe gains ([0-9.]+) .*rage from bladestorm_mh", log, re.M
    )
    if len(gain) != 5:
        raise ValueError(gain)
    for tick in range(5):
        values = []
        for i, hand in enumerate(["mh", "oh"]):
            start = (2 * tick + i) * count
            rows = hits[start : start + count]
            if len({r[2] for r in rows}) != count or any(
                r[1] != hand or r[0] != gain[tick][0] for r in rows
            ):
                raise ValueError(rows[0])
            amounts = [
                float(v) / (2 if kind == "crit" else 1) for _, _, _, v, kind in rows
            ]
            if max(amounts) - min(amounts) > 1.1e-6:
                raise ValueError(amounts)
            values.append(sum(amounts) / count)
        yield count, round(float(gain[tick][0]) * 1000), gain[tick][1], *values


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["targets", "ms", "rage", "mh", "oh"])
    for count in (1, 2, 5, 8, 9, 20, 24):
        writer.writerows(trace(sys.argv[1], count))
