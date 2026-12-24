"""Measure every target and hand of a single unbuffed Bladestorm in Live."""

import csv
from pathlib import Path
import re
import subprocess
import sys
from demise_reference import actions
from source import REVISION, BUILD


def encounter(sim, count, *options):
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
            *options,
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
    gain = re.findall(
        r"^([0-9.]+) Probe gains ([0-9.]+) .*rage from bladestorm_mh", log, re.M
    )
    if len(gain) != 5:
        raise ValueError(gain)
    return hits, gain


def waves(sim):
    hits, gain = encounter(
        sim,
        1,
        "raid_events=/adds,count=2,first=0.5,cooldown=3,duration=2,duration_stddev=0",
    )
    cursor = 0
    for (time, rage), units in zip(
        gain, [[1], [1, 2, 3], [1, 2, 3], [1], [1, 4, 5]], strict=True
    ):
        for hand, spell in [("mh", 50622), ("oh", 95738)]:
            for index, unit in enumerate(units):
                at, actual, target, damage, kind = hits[cursor]
                cursor += 1
                name = "Fluffy_Pillow" + (f"_{index}" if index else "")
                if (at, actual, target) != (time, hand, name):
                    raise ValueError((at, actual, target))
                yield round(float(at) * 1000), unit, spell, float(damage) / (
                    2 if kind == "crit" else 1
                ), (rage if hand == "mh" and index == 0 else 0)
    if cursor != len(hits):
        raise ValueError(len(hits))


def trace(sim, count):
    hits, gain = encounter(sim, count)
    if len(hits) != count * 10:
        raise ValueError((count, len(hits)))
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
    if sys.argv[2:] == ["--waves"]:
        writer.writerow(["ms", "target", "spell", "amount", "rage"])
        writer.writerows(waves(sys.argv[1]))
        sys.exit()
    writer.writerow(["targets", "ms", "rage", "mh", "oh"])
    for count in (1, 2, 5, 8, 9, 20, 24):
        writer.writerows(trace(sys.argv[1], count))
