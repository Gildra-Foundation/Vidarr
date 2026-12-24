"""One Fury Whirlwind, six damage events per target at Live timings."""

import csv
from pathlib import Path
import re
import subprocess
import sys
from source import REVISION, BUILD


def trace(sim, count, talent, waves=False):
    args = [
        s
        for s in Path("tests/rage.simc").read_text().splitlines()
        if not s.startswith(("actions", "spec_talents"))
    ]
    spec = "bloodthirst:1/raging_blow:1"
    if talent != "base":
        spec += "/improved_whirlwind:1"
        if talent != "improved":
            spec += f"/{talent}:1"
    log = subprocess.check_output(
        [
            sim,
            *args,
            "spec_talents=" + spec,
            f"desired_targets={count}",
            *(
                [
                    "raid_events=/adds,count=2,first=0.1,cooldown=3,duration=0.2,duration_stddev=0"
                ]
                if waves
                else []
            ),
            "max_time=1",
            "actions=whirlwind",
            "actions+=/wait,sec=1",
        ],
        text=True,
    )
    if BUILD + " Live" not in log or f"git build HEAD {REVISION}" not in log:
        raise ValueError("Wrong Live build")
    hits = re.findall(
        r"^([0-9.]+) Player 'Probe' Action 'whirlwind_\w+' \((\d+)\) hits Enemy '([^']+)' for ([0-9.]+) physical damage \((hit|crit)\)",
        log,
        re.M,
    )
    gain = re.findall(r"^0.000 Probe gains ([0-9.]+) .*rage from whirlwind", log, re.M)
    counts = [1, 1, 3, 3, 1, 1] if waves else [count] * 6
    if len(hits) != sum(counts) or len(gain) != 1:
        raise ValueError((count, talent, len(hits), gain))
    offset = 0
    for count in counts:
        group = hits[offset : offset + count]
        offset += count
        if (
            len(set((t, id) for t, id, *_ in group)) != 1
            or len(set(h[2] for h in group)) != count
        ):
            raise ValueError(group)
        values = [
            float(amount) / (2 if kind == "crit" else 1)
            for t, id, target, amount, kind in group
        ]
        if max(values) - min(values) > 1.1e-6:
            raise ValueError(values)
        yield talent, count, gain[0], round(float(group[0][0]) * 1000), group[0][
            1
        ], sum(values) / count


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["talent", "targets", "rage", "ms", "spell", "amount"])
    if sys.argv[2:] == ["--waves"]:
        writer.writerows(trace(sys.argv[1], 1, "meat_cleaver", True))
        sys.exit()
    for talent in ("base", "improved", "meat_cleaver", "carving_blades"):
        for count in (1, 2, 3, 5, 6, 20, 24):
            writer.writerows(trace(sys.argv[1], count, talent))
