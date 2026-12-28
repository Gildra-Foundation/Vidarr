"""Verify frozen Sudden Death predictions against the pinned external SimC.

Pass one or both grid CSVs. All inputs are read before any verification.
Each profile/branch uses one independent reference shared across grids.
At 100% health every Execute requires and consumes one Sudden Death stack.
The report provides successful triggers but no aggregate RPPM attempt count.
"""

import argparse
import csv
from hashlib import sha256
from math import fsum, isclose
from pathlib import Path
import sys

from check_rotation_report import COMPONENTS, number, require, rows, schema
import verify_fury_rotation as base

# Live specialization entry 112301, node 90430, selected at full rank.
CONTROL = base.ExecuteControl(
    entry=112301,
    aura="sudden_death",
    talents="CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGgxAAAAAACABAAAAAAAAAA",
    health=100,
)
SD = {"sd_per_s", "sd_consumed_per_s", "sd_uptime", "sd_tries_per_s"}
SOURCES = {**COMPONENTS, "execute": ("execute",)}


def predictions(paths):
    """Match complete predictions by grid and case. Never infer health from DPS."""
    grids = {}
    for path in paths:
        data = path.read_bytes()
        digest = sha256(data).hexdigest()
        group = {}
        grid = None
        for row in rows(data, path.name, schema(False, False, SOURCES) | SD):
            pair = row["profile"], row["branch"]
            label = f"{path.name} {'/'.join(pair)}"
            require(pair in base.CASES and pair not in group, f"{label} pair")
            grid = grid or row["grid"]
            require(row["grid"] == grid and grid in {"One", "Five"}, f"{label} grid")
            base.check(row, heroes="0", execute_phase="0")
            r = {
                k: number(v, label)
                for k, v in row.items()
                if k not in ("profile", "branch", "grid")
            }
            require(
                all(v >= 0 for v in r.values()) and r["dps"] > 0,
                f"{label} invalid metric",
            )
            require(
                0 < r["sd_uptime"] <= 1
                and r["execute_per_s"] > 0
                and abs(r["execute_per_s"] - r["sd_consumed_per_s"]) <= 1e-8
                and 0 < r["sd_consumed_per_s"] <= r["sd_per_s"] <= r["sd_tries_per_s"],
                f"{label} Sudden Death rates",
            )
            require(
                not any(
                    r[f"{k}_{unit}"]
                    for k in ("tc", "lightning", "slayer")
                    for unit in ("per_s", "dps")
                )
                and abs(fsum(r[f"{k}_dps"] for k in SOURCES) - r["dps"]) <= 5.01e-6,
                f"{label} damage",
            )
            # Do not impose a cost on Execute here. Its actual cost is a
            # question for the independent reference, including zero.
            require(
                abs(r["generated"] + r["refunded"] - r["spent"] - r["wasted"])
                <= 2.01e-8
                and abs(r["spent"] - r["execute_spend"] - 80 * r["rampage_per_s"])
                <= 4.11e-7,
                f"{label} rage balance",
            )
            group[pair] = dict(
                row,
                prediction_sha256=digest,
                execute_cost=r["execute_spend"] / r["execute_per_s"],
            )
        require(group.keys() == set(base.CASES), f"{path.name} incomplete cases")
        require(grid not in grids, f"{path.name} duplicate grid")
        grids[grid] = group
    require(grids, "no predictions")
    return grids


def actor(profile, branch):
    return base.actor(profile, branch, execute=True, control=CONTROL)


def reference(report, profile, branch, n, seconds, control=CONTROL):
    values = base.reference(
        report,
        profile,
        branch,
        n,
        seconds,
        heroes=bool(control.slayer_entries),
        execute=True,
        control=control,
    )
    player = report["sim"]["players"][0]
    (buff,) = [b for b in player["buffs"] if b["name"] == control.aura]
    base.check(buff, spell=52437)
    starts = number(buff["start_count"], "starts")
    refreshes = number(buff.get("refresh_count", 0), "refreshes")
    rate = (starts + refreshes) / seconds
    casts = values["simc_execute_per_s"]
    require(starts > 0 and refreshes >= 0 and casts > 0, "Sudden Death triggers")
    consumed = casts if control.health == 100 else None
    if "imminent_demise" in control.extra_auras:
        # sc_warrior.cpp:4546–4551. The 445606 aura is triggered on a
        # stack spend. Its applications do not count third-strike procs.
        (mark,) = [b for b in player["buffs"] if b["name"] == "imminent_demise"]
        base.check(mark, spell=445606)
        count = number(mark["start_count"], "Imminent Demise starts")
        count += number(mark.get("refresh_count", 0), "Imminent Demise refreshes")
        consumed = count / seconds
        if control.health == 100:
            require(isclose(consumed, casts), "missing Sudden Death spend")
    if consumed is not None:
        require(0 < consumed <= min(casts, rate) + 1e-10, "Sudden Death triggers")

    # sim_t::combat_end omits the warmup from resource_lost, as it
    # does from num_executes. The only other spender is Rampage.
    lost = number(
        player["collected_data"]["resource_lost"]["rage"]["mean"], "rage lost"
    )
    rampage = values["simc_rampage_per_s"] * seconds * 80
    spend = lost - rampage
    require(
        -1e-7 <= spend <= 40 * casts * seconds + 1e-7, "inconsistent total rage loss"
    )
    direct = cross_check_costs(player, n, spend, rampage)
    values.update(
        simc_sd_per_s=rate,
        simc_sd_refresh_per_s=refreshes / seconds,
        simc_sd_consumed_per_s=consumed,
        simc_sd_uptime=buff["uptime"] / 100,
        simc_spent=lost / seconds,
        simc_execute_spend=max(0, spend) / seconds,
        simc_execute_cost=max(0, spend) / seconds / casts,
        simc_execute_cost_with_warmup=direct,
    )
    return values


def cross_check_costs(player, n, spend, rampage):
    # action.cpp::consume_resource and stats.cpp::consume_resource record
    # positive costs under resource_gain. gain_t includes the warmup, so
    # subtract the n measured fights and verify the cost of the remainder.
    actions = {r["name"]: r for r in player["stats"]}
    direct = None
    for key, amount in (("rampage", rampage), ("execute", spend)):
        if key == "rampage" and not amount and key not in actions:
            continue
        action = actions[key]
        rage = action["resource_gain"]["rage"]
        actual = number(rage["actual"], key)
        count = number(rage["count"], key)
        warmup = (n + 1) * count - n * action["num_executes"]["mean"]
        extra = (n + 1) * actual - n * amount
        require(
            count > 0
            and actual >= 0
            and round(warmup) >= 0
            and isclose(warmup, round(warmup), abs_tol=1e-6),
            f"{key} resource count",
        )
        if key == "rampage":
            require(isclose(actual, count * 80), "rampage rage loss")
        else:
            require(-1e-5 <= extra <= 40 * round(warmup) + 1e-5, "execute rage loss")
            direct = actual / count
    return direct


def compare(grids, binary, n, seconds):
    base.verify_binary(binary)
    for profile, branch in base.CASES:
        text = actor(profile, branch)
        report = base.native(binary, text, n, seconds)
        observed = reference(report, profile, branch, n, seconds)
        for group in grids.values():
            expected = group[profile, branch]
            yield dict(
                **expected,
                error_pct=100 * (float(expected["dps"]) / observed["simc_dps"] - 1),
                **observed,
                n=n,
                seconds=seconds,
                seed=base.SEED,
                actor_sha256=sha256(text.encode()).hexdigest(),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path, nargs="+")
    parser.add_argument("--simc", type=Path, default=base.SIMC)
    parser.add_argument("--iterations", type=int, default=300)
    parser.add_argument("--seconds", type=int, default=1200)
    args = parser.parse_args()
    if args.iterations < 2 or not 900 <= args.seconds <= 1800:
        parser.error("need at least two iterations, 900–1800 seconds")
    try:
        frozen = predictions(args.predictions)
        results = list(
            compare(frozen, args.simc.resolve(), args.iterations, args.seconds)
        )
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    output = csv.DictWriter(sys.stdout, fieldnames=results[0], lineterminator="\n")
    output.writeheader()
    output.writerows(results)
