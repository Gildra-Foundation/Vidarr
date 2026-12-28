"""Fresh paired M70 controls for the largest refined Cold Steel gain discrepancy.

Selection used the original 300-iteration controls. Inference uses only
16 new seeds, pairing the two talent settings within each seed. The
intervals describe M70 sampling uncertainty for this one selected case.
"""

import argparse
import csv
from hashlib import sha256
from math import fsum, isclose
from pathlib import Path
from time import perf_counter

from check_fury_blood_pairs import estimate, gain
from check_rotation_report import DEFAULT, number, require, rows
import measure_fury_cold as study
import verify_fury_cold as cold
import verify_fury_rotation as base

FOLDER = DEFAULT / "cold"
DIGEST = "834d6d8a0252333a0357199f79d043cbc9a957b1c8528def0980bff172af0f12"
N, SECONDS = 180, 1200
SEEDS = tuple(2950003 + 1009 * i for i in range(16))
ACTIONS = (
    *base.HANDS,
    *base.ATTACKS,
    "slayers_strike",
    "thunder_clap",
    *base.LIGHTNING,
    base.EXECUTE_LIGHTNING,
    "execute",
)
METRICS = (
    "simc_dps",
    "simc_se",
    "simc_enrage_fraction",
    "simc_executioner_fraction",
    "simc_executioner_mean_stacks",
    *(f"simc_{a}_{k}" for a in ACTIONS for k in ("per_s", "dps")),
    *("simc_" + k for k in cold.BLEED),
)
COLUMNS = (
    "seconds",
    "n",
    "seed",
    "both",
    "actor_sha256",
    "forecast_sha256",
    "elapsed_s",
    *METRICS,
)


def actors():
    return [cold.Control("thane", 15, (on, on)).actor("low") for on in (0, 1)]


def frozen(folder):
    records, totals = study.audit(folder, True)
    refined = study.refined_files(folder)[15]
    require(
        any(r["file"] == refined.name and r["sha256"] == DIGEST for r in records),
        "changed refined forecast",
    )
    worst = max(totals, key=lambda row: abs(row["gain_error_pp"]))
    require(
        (worst["health"], worst["pair"], worst["flags"])
        == (15, ("low", "thane"), (1, 1)),
        "changed selected case",
    )
    (before,) = [
        r
        for r in totals
        if r["health"] == 15 and r["pair"] == worst["pair"] and r["flags"] == (0, 0)
    ]
    return before, worst


def run(folder, path, binary):
    frozen(folder)
    base.verify_binary(binary)
    original = base.SEED
    try:
        with path.open("x", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            for seed in SEEDS:
                base.SEED = seed
                for on, text in enumerate(actors()):
                    control = cold.Control("thane", 15, (on, on))
                    start = perf_counter()
                    observed = cold.reference(
                        base.native(binary, text, N, SECONDS),
                        "low",
                        control,
                        N,
                        SECONDS,
                    )
                    writer.writerow(
                        dict(
                            seconds=SECONDS,
                            n=N,
                            seed=seed,
                            both=on,
                            actor_sha256=sha256(text.encode()).hexdigest(),
                            forecast_sha256=DIGEST,
                            elapsed_s=f"{perf_counter()-start:.6f}",
                            **observed,
                        )
                    )
                    stream.flush()
    finally:
        base.SEED = original


def audit(path):
    texts = [sha256(text.encode()).hexdigest() for text in actors()]
    raw = {}
    for row in rows(path.read_bytes(), path.name, set(COLUMNS)):
        seed, on = int(row["seed"]), int(row["both"])
        require(
            seed in SEEDS and on in (0, 1) and (seed, on) not in raw,
            "invalid or duplicate pair",
        )
        base.check(
            row,
            n=str(N),
            seconds=str(SECONDS),
            actor_sha256=texts[on],
            forecast_sha256=DIGEST,
        )
        values = {k: number(row[k], k) for k in (*METRICS, "elapsed_s")}
        require(
            min(values.values()) >= 0
            and values["elapsed_s"] > 0
            and values["simc_se"] > 0,
            "invalid sample",
        )
        require(
            0 < values["simc_enrage_fraction"] <= 1
            and values["simc_executioner_fraction"]
            == values["simc_executioner_mean_stacks"]
            == 0,
            "invalid Thane aura",
        )
        cold.validate_bleed(values, on, True)
        require(
            values["simc_auto_attack_mh_per_s"] == values["simc_auto_attack_oh_per_s"],
            "desynchronized swings",
        )
        for a in (*ACTIONS, "gushing"):
            rate, damage = values[f"simc_{a}_per_s"], values[f"simc_{a}_dps"]
            active = a not in ("whirlwind", "slayers_strike") and (a != "gushing" or on)
            count = rate * SECONDS * N
            require(
                abs(count - round(count)) < 1e-6
                and (rate > 0) == active
                and (damage > 0) == active,
                f"invalid {a}",
            )
        # Cold Steel also changes rage, so unrelated action rates can move.
        values["other"] = fsum(values[f"simc_{a}_dps"] for a in ACTIONS)
        require(
            isclose(
                values["other"] + values["simc_gushing_dps"],
                values["simc_dps"],
                rel_tol=0,
                abs_tol=1e-7,
            ),
            "damage accounting",
        )
        raw[seed, on] = values
    require(len(raw) == 2 * len(SEEDS), "incomplete pairs")
    return [(raw[s, 0], raw[s, 1]) for s in SEEDS]


def summary(forecasts, pairs):
    require(len(pairs) == 16, "expected 16 pairs")
    before, after = forecasts
    predicted = after["gain_pct"]
    bleed = 100 * after["gushing_dps"] / before["dps"]
    results = {}
    for key, field, model in (
        ("gain", "simc_dps", predicted),
        ("gushing", "simc_gushing_dps", bleed),
        ("other", "other", predicted - bleed),
    ):
        # Paired delta method on the ratio of pooled means, t(15).
        # Estimate other directly to preserve covariance within each pair.
        avg, se = gain(pairs, field)
        half = 2.13145 * se
        results[key] = dict(
            rust=model,
            mean=avg,
            se=se,
            lo=avg - half,
            hi=avg + half,
            gap=model - avg,
            inside=avg - half <= model <= avg + half,
        )
    return results


def wound_rates(pairs):
    """Use one independent observation per seed, preserving DPS/tick covariance."""
    require(len(pairs) == 16, "expected 16 pairs")
    rows = [on for _, on in pairs]
    rates = [on["simc_gushing_effective_ticks_per_s"] for on in rows]
    damage = [on["simc_gushing_dps"] for on in rows]
    ticks, se = estimate(rates)
    require(ticks > 0, "missing tick rate")
    amount = estimate(damage)[0] / ticks
    _, amount_se = estimate(
        [(x - amount * y) / ticks for x, y in zip(damage, rates, strict=True)]
    )
    return dict(
        gushing_per_s=estimate([on["simc_gushing_per_s"] for on in rows]),
        gushing_effective_ticks_per_s=(ticks, se),
        per_tick=(amount, amount_se),
    )


def show(forecasts, pairs):
    after = forecasts[1]
    print("original gain lower95 upper95 gap_pp inside")
    print(
        after["simc_gain_pct"],
        after["simc_gain_lo"],
        after["simc_gain_hi"],
        after["gain_error_pp"],
        after["simc_gain_lo"] <= after["gain_pct"] <= after["simc_gain_hi"],
    )
    print("paired elapsed_s", fsum(v["elapsed_s"] for pair in pairs for v in pair))
    print("metric rust paired_mean se lower95 upper95 gap_pp inside")
    for key, metrics in summary(forecasts, pairs).items():
        print(
            key,
            *(f"{v:.8f}" for k, v in metrics.items() if k != "inside"),
            metrics["inside"],
        )

    print("metric rust paired_mean se lower95 upper95 inside")
    for key, (avg, se) in wound_rates(pairs).items():
        value = (
            after["gushing_dps"] / after["gushing_effective_ticks_per_s"]
            if key == "per_tick"
            else after[key]
        )
        half = 2.13145 * se
        print(key, value, avg, se, avg - half, avg + half, abs(value - avg) <= half)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=FOLDER)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", type=Path, metavar="SIMC")
    mode.add_argument("--check", type=Path, metavar="CSV")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.run) != bool(args.output):
        parser.error("--run SIMC requires --output PATH and vice versa")
    if args.run:
        run(args.folder, args.output, args.run.resolve())
    show(
        frozen(args.folder),
        audit(args.output or args.check or args.folder / "paired/sample.csv"),
    )
