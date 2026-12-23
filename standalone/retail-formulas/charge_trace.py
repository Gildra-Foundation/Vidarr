"""Retain only observable timer events from two deterministic SimC logs."""

from decimal import Decimal
import re
import subprocess
import sys
from charge_reference import talents
from source import REVISION, BUILD


def ms(raw):
    return int(Decimal(raw) * 1000)


def parse(log, mask):
    if REVISION not in log or BUILD not in log:
        raise ValueError("Unexpected SimC build")
    for line in log.splitlines():
        if "starts cooldown for Action" in line and "Cooldown raging_blow," in line:
            m = re.fullmatch(
                r"([0-9.]+) Player 'Probe' starts cooldown for Action '(crushing_blow|raging_blow)' \(\d+\) \(Cooldown raging_blow, (\d+)/(\d+)\)\. Duration=([0-9.]+) Delay=0.000\. (?:Ready now|Will be ready at ([0-9.]+))\.",
                line,
            )
            if not m:
                raise ValueError(line)
            t, name, current, capacity, duration, ready = m.groups()
            yield mask, ms(t), name, current, capacity, ms(duration), ms(ready or "0")
        elif "Probe recharge cooldown raging_blow regenerated charge" in line:
            m = re.match(
                r"([0-9.]+) .*current=(\d+), total=(\d+), next=([0-9.]+)", line
            )
            if not m:
                raise ValueError(line)
            t, current, capacity, nxt = m.groups()
            yield mask, ms(t), "recharge", current, capacity, 0, ms(nxt)
        elif "starts cooldown hack_and_slash with duration" in line:
            yield mask, ms(line.split()[0]), "refund", 0, 0, ms(line.split()[-1]), 0


if __name__ == "__main__":
    print("mask,time_ms,event,current,capacity,duration_ms,ready_or_next_ms")
    for mask in [0, 5]:
        log = subprocess.check_output(
            [sys.argv[1], "tests/rage.simc", talents(mask), "max_time=90"],
            stderr=subprocess.STDOUT,
            text=True,
        )
        for row in parse(log, mask):
            print(*row, sep=",")
