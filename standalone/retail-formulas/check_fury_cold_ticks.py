"""Aggregate-only M70 diagnostics for Cold Steel at 15% health, low Thane.

The default replays cold/ticks/sample.csv. Use --check CSV for a separate
sample or --run SIMC --output NEW_CSV for a new independent measurement.
Use --predictions DIR to compare a later 2/2 forecast retrospectively.
One Bloodthirst and eight seconds isolate unrefreshed full tick amounts.
The normal rotation repeats the frozen M70 checks to retain synchronized
hit and crit sums. No time series or individual iterations are saved.
"""

import argparse
import csv
from hashlib import sha256
from math import isclose
from pathlib import Path

import check_fury_cold_pairs as paired
from check_rotation_report import number, require, rows
import measure_fury_cold as study
import verify_fury_cold as cold
import verify_fury_rotation as base

PLAN = {"single": (300, 8), "rotation": (cold.N, cold.SECONDS)}
METRICS = (
    "applications",
    "ticks",
    "tick_seconds",
    "damage",
    *(
        f"{kind}_{stat}"
        for kind in ("hit", "crit")
        for stat in ("count", "damage", "min", "max")
    ),
)
COLUMNS = (
    "mode",
    "bloodborne",
    "seed",
    "n",
    "seconds",
    "actor_sha256",
    "forecast_sha256",
    *METRICS,
)


def forecasts(folder, predictions=None):
    records, totals = study.audit(folder, True)
    require(
        any(
            r["file"] == "cold-2-2-15.csv" and r["sha256"] == paired.DIGEST
            for r in records
        ),
        "unexpected refined predictions",
    )
    if predictions is not None:
        # The comparison retains its original forecast digest. A new
        # manifest identifies the later, retrospective Rust estimates.
        _, totals = study.audit(folder, True, predictions)
    return {
        r["flags"]: r
        for r in totals
        if r["pair"] == ("low", "thane") and r["health"] == 15
    }


def actor(mode, blood):
    control = cold.Control("thane", 15, (1, blood))
    text = control.actor("low")
    if mode == "single":
        lines = [
            l for l in text.splitlines() if not l.startswith(("actions=", "actions+="))
        ]
        lines.insert(-2, "actions=bloodthirst,if=time<1")
        text = "\n".join(lines) + "\n"
    return control, text


def collect(binary, mode, blood):
    n, seconds = PLAN[mode]
    control, text = actor(mode, blood)
    data = base.native(binary, text, n, seconds)
    base.check(data, git_revision="18428cd", no_networking=True)
    s = data["sim"]
    base.check(s["options"], average_range=1, **base.settings(n, seconds))
    base.check(s["options"]["dbc"], version_used="Live")
    base.check(s["options"]["dbc"]["Live"], wow_version="12.1.0.69587")
    (player,) = s["players"]
    stats = {r["name"]: r for r in player["stats"]}
    if mode == "rotation":
        cold.reference(data, "low", control, n, seconds)
    else:
        require(not s["overrides"] and not s["sim_auras"], "unexpected raid modifiers")
        (target,) = s["targets"]
        base.check(target, level=93, name="execute_target_15")
        base.verify_actor(player, "low", "thane", True, control=control)
        base.check(
            player["collected_data"]["fight_length"], count=n, min=seconds, max=seconds
        )
        require(
            set(stats)
            == {"berserker_stance", "bloodthirst", "bloodthirst_heal", "gushing_wound"},
            "unexpected action",
        )
        base.check(stats["bloodthirst"]["num_executes"], count=n, sum=n)
    w = stats["gushing_wound"]
    base.check(w, id=385042, type="damage", school="physical")
    base.check(
        w["num_executes"],
        count=n,
        sum=stats["bloodthirst"]["direct_results"]["crit"]["count"]["sum"],
    )
    for key in ("num_ticks", "total_tick_time", "actual_amount"):
        base.check(w[key], count=n)
    values = dict(
        applications=w["num_executes"]["sum"],
        ticks=w["num_ticks"]["sum"],
        tick_seconds=w["total_tick_time"]["sum"],
        damage=w["actual_amount"]["sum"],
    )
    # The per-result actual_amount sums can include the warm-up. Use
    # their extrema only. fight_actual_amount and count exclude warm-up.
    for kind in ("hit", "crit"):
        result = w["tick_results"][kind]
        for k in ("fight_actual_amount", "count"):
            base.check(result[k], count=n)
        values[f"{kind}_count"] = result["count"]["sum"]
        values[f"{kind}_damage"] = result["fight_actual_amount"]["sum"]
        for k in ("min", "max"):
            values[f"{kind}_{k}"] = result["actual_amount"][k]
    return dict(
        mode=mode,
        bloodborne=blood,
        seed=base.SEED,
        n=n,
        seconds=seconds,
        actor_sha256=sha256(text.encode()).hexdigest(),
        forecast_sha256=paired.DIGEST,
        **values,
    )


def run(folder, path, binary):
    forecasts(folder)
    base.verify_binary(binary)
    with path.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        for mode in PLAN:
            for blood in (0, 1):
                writer.writerow(collect(binary, mode, blood))
                stream.flush()


# Low Pandaren, no item or raid modifiers. Level 90 ratings are below DR.
# See fury/equipped.rs, ratings.rs and fury/bloodbath.rs::periodic_bleed.
CRIT = 0.05 + 600 / 4600


def full_hits(blood):
    # action.cpp:1441-1470 rounds the flat base (zero) to three decimals.
    # With average_range=1 the AP term and its multipliers stay fractional.
    # 385042 #1, 137050 #2, 1265406 #1, 76856 #2 and 184362 #5.
    power = 620 + 1300 + 6 * 100
    off = 0.405 * power * 1.22 * (1 + 100 / 5400) * (1.2 if blood else 1)
    return off, off * (1 + (8 + 1000 / 46 + 15) * 0.014)


def close(x, y):
    return isclose(x, y, rel_tol=1e-11, abs_tol=1e-9)


def enrage_share(damage_per_weight, off, on):
    share = (damage_per_weight - off) / (on - off)
    require(0 <= share <= 1, "tick damage outside Enrage range")
    return share


def measured_share(row, off, on):
    # action.cpp:2070-2088,5214 and dot.cpp:656. A partial tick consumes
    # its actual time, and crit doubles its scaled amount. Removing that
    # multiplier before mixing the two outcomes gives the exact fraction
    # of paid tick weight under Enrage, even with correlated sample crits.
    weight = row["tick_seconds"] / 2
    normal = row["hit_damage"] + row["crit_damage"] / 2
    share = enrage_share(normal / weight, off, on)
    ms = share * row["tick_seconds"] * 1000
    require(abs(ms - round(ms)) < 1e-4, "nonintegral Enrage tick milliseconds")
    return share


def check_row(row, mode, blood):
    require(min(row.values()) > 0, "missing tick observation")
    for key in ("applications", "ticks", "hit_count", "crit_count"):
        require(row[key].is_integer(), "invalid event count")
    require(
        row["ticks"] == row["hit_count"] + row["crit_count"]
        and close(row["damage"], row["hit_damage"] + row["crit_damage"]),
        "tick totals",
    )
    n, seconds = PLAN[mode]
    weight = row["tick_seconds"] / 2
    require(
        weight <= min(row["ticks"], 3 * row["applications"], seconds * n / 2)
        and abs(weight * 2000 - round(weight * 2000)) < 1e-4,
        "invalid tick duration",
    )
    off, on = full_hits(blood)
    for k, factor in (("hit", 1), ("crit", 2)):
        lo, hi = row[k + "_min"] / factor, row[k + "_max"] / factor
        avg = row[k + "_damage"] / (factor * row[k + "_count"])
        require(close(hi, on) and lo <= avg <= hi, "tick damage bounds")
        if mode == "single":
            require(close(lo, off), "unexpected full tick")
        else:
            # Even the smallest fractional amount must correspond to
            # a legal whole-millisecond slice of one of the two states.
            require(
                any(
                    1 <= round(t) <= 2000 and close(t, round(t))
                    for t in (2000 * lo / off, 2000 * lo / on)
                ),
                "invalid partial tick",
            )
    share = measured_share(row, off, on)
    if mode == "single":
        # Fresh Meat guarantees Enrage on the opening Bloodthirst. A tick
        # at the exact 4 s expiry lacks the buff, as does the tick at 6 s.
        require(
            row["applications"] <= n
            and weight == row["ticks"] == 3 * row["applications"]
            and close(share, 1 / 3),
            "unexpected isolated Enrage or refresh",
        )
    else:
        require(weight < row["ticks"], "no fractional ticks")
    return share


def audit(path):
    raw = {}
    for r in rows(path.read_bytes(), path.name, set(COLUMNS)):
        mode, blood = r["mode"], int(r["bloodborne"])
        require(
            mode in PLAN and blood in (0, 1) and (mode, blood) not in raw,
            "invalid or duplicate probe",
        )
        n, seconds = PLAN[mode]
        _, text = actor(mode, blood)
        base.check(
            r,
            seed=str(base.SEED),
            n=str(n),
            seconds=str(seconds),
            forecast_sha256=paired.DIGEST,
            actor_sha256=sha256(text.encode()).hexdigest(),
        )
        values = {k: number(r[k], k) for k in METRICS}
        check_row(values, mode, blood)
        raw[mode, blood] = values
    require(len(raw) == 4, "incomplete tick controls")
    for mode in PLAN:
        a, b = raw[mode, 0], raw[mode, 1]
        for k in METRICS:
            scale = 1.2 if k.endswith(("damage", "min", "max")) else 1
            require(close(b[k], scale * a[k]), f"Bloodborne {k}")
    return raw


def decompose(prediction, observed, blood):
    off, on = full_hits(blood)
    duration = cold.N * cold.SECONDS
    rate = observed["tick_seconds"] / (2 * duration)
    amount = observed["damage"] / duration
    require(
        close(rate, prediction["simc_gushing_effective_ticks_per_s"])
        and close(amount, prediction["simc_gushing_dps"])
        and close(
            observed["applications"] / duration, prediction["simc_gushing_per_s"]
        ),
        "does not reproduce the original M70 control",
    )
    pred_rate = prediction["gushing_effective_ticks_per_s"]
    pred_tick = prediction["gushing_dps"] / pred_rate
    rust_share = enrage_share(pred_tick / (1 + CRIT), off, on)
    m70_share = measured_share(observed, off, on)
    expected = (off + (on - off) * m70_share) * (1 + CRIT)
    actual = amount / rate
    # Hold predicted per-tick value fixed while replacing the rate.
    # Then replace the Enrage share and finally the sampled crit reward.
    terms = dict(
        rate_dps=(pred_rate - rate) * pred_tick,
        enrage_dps=rate * (pred_tick - expected),
        crit_dps=rate * (expected - actual),
    )
    gap = prediction["gushing_dps"] - amount
    require(close(gap, sum(terms.values())), "damage decomposition")
    return dict(
        hit_off=off,
        hit_on=on,
        expected_off=off * (1 + CRIT),
        expected_on=on * (1 + CRIT),
        rust_share=rust_share,
        m70_share=m70_share,
        share_gap_pp=100 * (rust_share - m70_share),
        rust_tick=pred_tick,
        m70_tick=actual,
        m70_expected_crit_tick=expected,
        gap_dps=gap,
        **terms,
    )


def show(folder, path, replacement=None):
    predictions = forecasts(folder, replacement)
    if replacement:
        print("retrospective forecasts", replacement)
    measured = audit(path)
    for blood in (0, 1):
        single, rotation = measured["single", blood], measured["rotation", blood]
        print(
            "bloodborne",
            blood,
            "single_full_ticks",
            single["ticks"],
            "rotation_ticks",
            rotation["ticks"],
            "rotation_weight",
            rotation["tick_seconds"] / 2,
        )
        for k, v in decompose(predictions[1, blood], rotation, blood).items():
            print(k, f"{v:.9f}")
    # Earlier paired controls retain only totals. This is an implied
    # share of expected damage with the theoretical crit multiplier,
    # unlike the direct split conditional on observed hit and crit sums.
    sample = paired.audit(folder / "paired/sample.csv")
    contrast = paired.summary((predictions[0, 0], predictions[1, 1]), sample)
    print("paired_metric rust mean lower95 upper95 gap_pp")
    for metric, result in contrast.items():
        print(
            metric, *(f"{result[k]:.9f}" for k in ("rust", "mean", "lo", "hi", "gap"))
        )
    avg, se = paired.wound_rates(sample)["per_tick"]
    off, on = full_hits(1)
    print(
        "paired_implied_share lower95 upper95",
        *(
            f"{enrage_share(t/(1+CRIT),off,on):.9f}"
            for t in (avg, avg - 2.13145 * se, avg + 2.13145 * se)
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=paired.FOLDER)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", type=Path, metavar="SIMC")
    mode.add_argument("--check", type=Path, metavar="CSV")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--predictions", type=Path, metavar="DIR")
    args = parser.parse_args()
    if bool(args.run) != bool(args.output):
        parser.error("--run SIMC requires --output PATH and vice versa")
    if args.run:
        if args.predictions:
            parser.error("--predictions requires offline verification")
        run(args.folder, args.output, args.run.resolve())
    show(
        args.folder,
        args.output or args.check or args.folder / "ticks/sample.csv",
        args.predictions,
    )
