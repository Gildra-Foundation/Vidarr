"""Falsify one archived fact at a time, keeping dependent control files untouched."""

from copy import deepcopy
from pathlib import Path
import compare as c

HERE = Path(__file__).resolve().parent
_, lots, classes = c.market()
a, b = c.read_runs(HERE / "precision")
key = "profile 0"


def check(plate, control):
    c.verify(plate, control, 4096, lots, classes, key)


def damage(case, edit):
    plate, control = deepcopy(a[0]), deepcopy(b[0])
    edit(plate, control)
    try:
        check(plate, control)
    except ValueError as exc:
        if str(exc) != key:
            raise
        print(case, "rejected")
    else:
        raise ValueError(f"unnoticed damage {case}")


check(a[0], b[0])
print("original verified")
damage("profile", lambda a, b: a["actor"].update(level=90))
damage("reuse_seed", lambda a, b: b["control"].update(seed=a["checked"]["seed"]))
damage("shallow", lambda a, b: b["control"].update(groups=64))
damage("selection", lambda a, b: a["frozen"]["predictions"].pop())
damage("outsider", lambda a, b: b["control"]["ranking"].pop())
damage("price", lambda a, b: a["checked"]["ranking"][0].update(price=1))
damage("gain", lambda a, b: b["control"]["ranking"][1].update(gain_pct=1.0))
damage(
    "contrast",
    lambda a, b: a["checked"]["ranking"][1]["vs_leader"].update(delta_dps=-1),
)
damage(
    "unresolved",
    lambda a, b: a["summary"].update(unresolved=not a["summary"]["unresolved"]),
)
damage(
    "refinement", lambda a, b: a["checked"]["contrasts"].update(next_groups=4 * 4096)
)


def shift_error(a, b):
    v = next(x for x in a["checked"]["ranking"] if x["index"] == 0)
    v["vs_leader"]["se_dps"] *= 1.02


damage("paired_se", shift_error)
check(a[0], b[0])
print("restored verified")
