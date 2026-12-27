"""One-time export of equipped spell rates for the archived 120 s Slayer.

Only the original, unmodified player is allowed here. The market scorer does
not open SimC reports, query the simulator or read any candidate DPS.
"""

import json
from pathlib import Path
import sys
from math import isclose

from .fury90_combat import control, line
from .fury90_screen import profile, result, fields


def components(actions):
    for action in actions:
        yield from components(action.get("children", ()))
        total = action.get("actual_amount", {}).get("mean", 0.0)
        accounted = 0.0
        for mode in ("direct", "tick"):
            rows = action.get(mode + "_results")
            if not rows or not total:
                continue
            if set(rows) - {"miss", "hit", "crit"}:
                raise ValueError("unaccounted damage result")
            hit, crit = (rows[k]["count"]["mean"] for k in ("hit", "crit"))
            damage, critical = (
                rows[k]["fight_actual_amount"]["mean"] for k in ("hit", "crit")
            )
            if min(hit, crit, damage, critical) <= 0:
                raise ValueError("missing hit or critical observation")
            accounted += damage + critical
            yield action["id"], action["name"], mode, (hit + crit) / 120, crit / (
                hit + crit
            ), damage / hit, critical / crit
        if not isclose(accounted, total, rel_tol=1e-10):
            raise ValueError("unaccounted damage source")


def export(path):
    data = json.loads(path.read_bytes())
    lines, equipped, consumes = profile()
    talents = next(x.split("=", 1)[1] for x in lines if x.startswith("talents="))
    opts = dict(
        iterations=2001,
        threads=1,
        max_time=120,
        vary_combat_length=0,
        fixed_time=True,
        desired_targets=1,
        optimal_raid=1,
        fight_style="Patchwerk",
        deterministic=0,
        target_error=0,
    )
    baseline = result(data, opts, talents, consumes, equipped, None, 301901)
    (actor,) = data["sim"]["players"]
    for key, cmd in equipped.items():
        expected = fields(cmd)
        expected.pop("context", None)
        if fields(actor["gear"][key]["encoded_item"]) != expected:
            raise ValueError("unexpected calibration gear")
    rows = list(components(actor["stats"]))
    if not isclose(
        sum(rate * ((1 - c) * h + c * k) for _, _, _, rate, c, h, k in rows),
        baseline["dps"],
        rel_tol=1e-10,
    ):
        raise ValueError("incomplete decomposition")
    _, owned = control()
    yield talents
    yield line(owned, {}).strip()
    yield "id name type hits_per_second crit_probability mean_hit mean_crit"
    for row in rows:
        yield " ".join(map(str, row))


if __name__ == "__main__":
    print(*export(Path(sys.argv[1])), sep="\n")
