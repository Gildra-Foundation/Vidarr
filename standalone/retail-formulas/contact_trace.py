"""Reproduce the 24-yard native MID2 contact trace at seed 12345."""

import subprocess
import sys
from melee_control import arguments
from rage_reference import profile_args


def trace(sim):
    args = arguments(("MID2", 0))
    log = subprocess.check_output(
        [
            sim,
            *[s for s in profile_args(True, args) if not s.startswith("gear_")],
            *args,
            "debug=1",
            "log=1",
            "max_time=45",
            "raid_events+=/movement,first=10,cooldown=10,distance=24",
        ],
        text=True,
    )
    if "18428cd" not in log:
        raise ValueError("Revision")
    matches = [
        "performs Action 'charge' (100)",
        "Action 'auto_attack_mh' (0) is canceled",
        "Action 'auto_attack_oh' (0) is canceled",
        "Action 'bloodbath_dot' (113344) ticks",
        "performs Action 'auto_attack_mh' (0)",
        "performs Action 'auto_attack_oh' (0)",
    ]
    for s in log.splitlines():
        if (
            s.startswith(("10.", "11."))
            and float(s.split()[0]) < 11.1
            and ("movement towards target" in s or any(m in s for m in matches))
        ):
            print(s)


if __name__ == "__main__":
    trace(sys.argv[1])
