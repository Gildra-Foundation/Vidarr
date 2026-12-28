"""One-way external check of frozen five-point Execute + Deep Wounds forecasts.

The Fury main-hand impact applies 262115 once (sc_warrior.cpp:4454).
SimC reports completed ticks and their durations. The unobserved final
fraction of a one-second interval is at most 1 / seconds of combat.
It does not report the effective tick mass in the rolling multiplier.
"""

import argparse
import csv
from hashlib import sha256
from math import fsum, isclose
from pathlib import Path
import sys

from check_rotation_report import COMPONENTS, check_rage, number, require, rows, schema
import verify_fury_rotation as base

N, SECONDS = 300, 1200
SOURCES = {**COMPONENTS, "execute": ("execute",)}
WOUNDS = {
    "wounds_dps",
    "wounds_ticks_per_s",
    "wounds_uptime",
    "wounds_effective_ticks_per_s",
}
OBSERVED = {k for k in schema(True, False, SOURCES) if k.startswith("simc_")} | {
    "simc_deep_wounds_dps",
    "simc_deep_wounds_per_s",
    "simc_wounds_ticks_per_s",
    "simc_wounds_uptime",
    "simc_wounds_refresh_per_s",
}


class Control:
    health = 15
    talents = "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGgBAAAAAQAIAAAAAAAwAAA"
    spec_entries = (136451,)
    auras = attacks = actions = ()
    damage_sources = ("deep_wounds",)

    @staticmethod
    def validate(branch, heroes, execute):
        require(branch in base.BRANCHES and not heroes and execute, "Deep Wounds mode")


def actor(profile, branch):
    return base.actor(profile, branch, execute=True, control=Control)


def predictions(path, bins=1):
    raw = path.read_bytes()
    signature = sha256(raw).hexdigest()
    columns = schema(False, False, SOURCES) | WOUNDS
    if bins != 1:
        columns.add("weapon_bins")
    found = {}
    for row in rows(raw, path.name, columns):
        pair = row["profile"], row["branch"]
        label = f"{path.name} {'/'.join(pair)}"
        require(pair in base.CASES and pair not in found, f"{label} pair")
        base.check(row, grid="Five", execute_phase="1", heroes="0")
        require(row.get("weapon_bins", "1") == str(bins), f"{label} bins")
        require(0 < int(row["states"]) <= int(row["links"]), f"{label} size")
        r = {
            k: number(v, label)
            for k, v in row.items()
            if k not in ("profile", "branch", "grid")
        }
        require(
            all(v >= 0 for v in r.values())
            and r["residual"] <= 1e-10
            and r["enrage"] <= 1
            and r["idle"] <= 1,
            f"{label} bounds",
        )
        check_rage(r, label)
        for name in SOURCES:
            enabled = name not in ("tc", "lightning", "slayer") and (
                name != "ww" or pair[1] == "slayer"
            )
            require(
                (r[f"{name}_dps"] > 0) == enabled
                and (name == "auto" or (r[f"{name}_per_s"] > 0) == enabled),
                f"{label} {name} scope",
            )
        require(
            r["wounds_dps"] > 0
            and abs(fsum(r[f"{k}_dps"] for k in SOURCES) + r["wounds_dps"] - r["dps"])
            <= 5.51e-6,
            f"{label} total damage",
        )
        # No haste or fractional final ticks on this one-second DoT. Early
        # refresh redistributes the remaining damage over the new duration.
        ticks = r["wounds_ticks_per_s"]
        mass = r["wounds_effective_ticks_per_s"]
        require(
            0 < r["wounds_uptime"] <= 1
            and abs(r["wounds_uptime"] - ticks) < 1e-7
            and 0 < ticks <= mass + 1e-8
            and abs(mass - 6 * r["execute_per_s"]) <= 3.51e-8,
            f"{label} rolling bleed",
        )
        found[pair] = dict(row, prediction_sha256=signature)
    require(found.keys() == set(base.CASES), "incomplete Deep Wounds forecasts")
    return found


def observed(row, pair):
    label = "/".join(pair)
    obs = {k: number(row[k], label) for k in OBSERVED}
    require(
        all(v >= 0 for v in obs.values()) and obs["simc_enrage_fraction"] <= 1,
        f"{label} reference bounds",
    )
    for action in (*base.HANDS, *base.ATTACKS, "execute", "deep_wounds"):
        # SimC omits Rampage if Execute consumes the entire Slayer budget.
        active = action != "whirlwind" or pair[1] == "slayer"
        rate = obs[f"simc_{action}_per_s"]
        if action == "rampage" and pair[1] == "slayer" and rate == 0:
            active = False
        require(
            (rate > 0) == active and (obs[f"simc_{action}_dps"] > 0) == active,
            f"{label} {action} activity",
        )
    damage = fsum(v for k, v in obs.items() if k.endswith("_dps") and k != "simc_dps")
    require(abs(damage - obs["simc_dps"]) <= 1e-7, f"{label} damage")
    casts = obs["simc_execute_per_s"]
    ticks = obs["simc_wounds_ticks_per_s"]
    require(
        casts == obs["simc_deep_wounds_per_s"]
        and obs["simc_wounds_refresh_per_s"] < casts
        and 0 < ticks <= min(1, 6 * casts + 1e-10)
        and isclose(ticks, obs["simc_wounds_uptime"], abs_tol=1e-10),
        f"{label} wound applications or ticks",
    )
    return obs


def reference(report, profile, branch, n=N, seconds=SECONDS):
    values = base.reference(
        report, profile, branch, n, seconds, execute=True, control=Control
    )
    (player,) = report["sim"]["players"]
    (dot,) = [s for s in player["stats"] if s["name"] == "deep_wounds"]
    base.check(dot, id=262115, school="physical", type="damage")
    for key in (
        "num_executes",
        "num_ticks",
        "num_tick_results",
        "total_tick_time",
        "num_refreshes",
    ):
        base.check(dot[key], count=n)
    # fight_actual_amount and count exclude SimC's warm-up iteration.
    outcomes = dot["tick_results"]
    require(outcomes.keys() == {"crit", "hit"}, "unexpected Deep Wounds results")
    ticks = dot["num_ticks"]["mean"]
    require(
        ticks == dot["num_tick_results"]["mean"]
        and isclose(ticks, fsum(o["count"]["mean"] for o in outcomes.values()))
        and isclose(
            dot["compound_amount"],
            fsum(o["fight_actual_amount"]["mean"] for o in outcomes.values()),
        ),
        "Deep Wounds tick reconciliation",
    )
    values.update(
        simc_wounds_ticks_per_s=ticks / seconds,
        simc_wounds_uptime=dot["total_tick_time"]["mean"] / seconds,
        simc_wounds_refresh_per_s=dot["num_refreshes"]["mean"] / seconds,
    )
    require(values.keys() == OBSERVED, "unexpected external metrics")
    observed(values, (profile, branch))
    return values


def compare(frozen, binary):
    base.verify_binary(binary)
    for pair in base.CASES:
        text = actor(*pair)
        values = reference(base.native(binary, text, N, SECONDS), *pair)
        yield dict(
            **frozen[pair],
            n=N,
            seconds=SECONDS,
            seed=base.SEED,
            actor_sha256=sha256(text.encode()).hexdigest(),
            error_pct=100 * (float(frozen[pair]["dps"]) / values["simc_dps"] - 1),
            **values,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prediction", type=Path)
    parser.add_argument("--simc", type=Path, default=base.SIMC)
    args = parser.parse_args()
    result = list(compare(predictions(args.prediction), args.simc.resolve()))
    writer = csv.DictWriter(sys.stdout, fieldnames=result[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(result)
