"""Independent, paired M70 controls for high Slayer at 15% health.

The study reads only frozen predictions. It runs one process at a time
and inspects aggregate summary metrics, never combat histories.
"""

import argparse
import csv
from hashlib import sha256
from math import fsum, isclose, sqrt
from pathlib import Path
from statistics import mean, stdev
import sys
from time import perf_counter

from check_rotation_report import DEFAULT, number, require, rows
import verify_fury_blood as blood
import verify_fury_rotation as base

FOLDER = DEFAULT / "blood"
DIGEST = "0873c7966dad4bee5f5a07fbcba9f5c79709a9b0eb25daddc0831389b8352392"
BUDGET = {1200: 60, 12000: 6}
PAIRS = 16
ACTIONS = (*base.HANDS, *base.ATTACKS, "execute", "slayers_strike")
METRICS = (
    "simc_dps",
    "simc_se",
    "simc_enrage_fraction",
    "simc_executioner_fraction",
    "simc_executioner_mean_stacks",
    *(f"simc_{name}_{metric}" for name in ACTIONS for metric in ("per_s", "dps")),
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


def plan():
    for k, seconds in enumerate(BUDGET):
        for i in range(PAIRS):
            yield seconds, 2910001 + 1009 * (PAIRS * k + i)


def actors():
    return [blood.Control("slayer", 15, (v, v)) for v in (0, 1)]


def frozen(folder):
    path = folder / blood.FORECAST[15]
    require(sha256(path.read_bytes()).hexdigest() == DIGEST, "changed forecasts")
    blood.groups(path, 15)
    with path.open() as stream:
        return [
            r
            for r in csv.DictReader(stream)
            if (r["profile"], r["branch"]) == ("high", "slayer")
            and r["ragedrinker"] == r["scent_of_blood"]
        ]


class NoRampage(blood.Control):
    @property
    def auras(self):
        # A rare spell may never fire across all iterations of a batch.
        # Only relax presence of this one buff if its source was absent.
        return ("ragedrinker",)


def observe(binary, control, text, n, seconds):
    data = base.native(binary, text, n, seconds)
    player = data["sim"]["players"][0]
    buffs = {v["name"]: v for v in player["buffs"]}
    if "scent_of_blood" in control.auras and "scent_of_blood" not in buffs:
        require(
            not any(
                a["name"] == "rampage" and a["num_executes"]["mean"] > 0
                for a in player["stats"]
            ),
            "absent Scent despite Rampage",
        )
        control = NoRampage(control.branch, control.health, control.flags)
    result = base.reference(
        data, "high", "slayer", n, seconds, True, True, control=control
    )
    for name in control.auras:
        base.check(
            buffs[name], spell={"scent_of_blood": 1265399, "ragedrinker": 1265403}[name]
        )
        require(buffs[name]["uptime"] > 0, "inactive aura")
    return {k: result[k] for k in METRICS}


def run(folder, path, binary):
    frozen(folder)
    base.verify_binary(binary)
    original = base.SEED
    try:
        with path.open("x", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            for seconds, seed in plan():
                base.SEED = seed
                n = BUDGET[seconds]
                for on, control in enumerate(actors()):
                    text = control.actor("high")
                    start = perf_counter()
                    metrics = observe(binary, control, text, n, seconds)
                    elapsed = perf_counter() - start
                    writer.writerow(
                        dict(
                            seconds=seconds,
                            n=n,
                            seed=seed,
                            both=on,
                            actor_sha256=sha256(text.encode()).hexdigest(),
                            forecast_sha256=DIGEST,
                            elapsed_s=f"{elapsed:.6f}",
                            **metrics,
                        )
                    )
                    stream.flush()
                print("paired", seconds, seed, file=sys.stderr, flush=True)
    finally:
        base.SEED = original


def audit(path):
    expected = set(plan())
    texts = [sha256(control.actor("high").encode()).hexdigest() for control in actors()]
    raw = {}
    for row in rows(path.read_bytes(), path.name, set(COLUMNS)):
        seconds, seed, on = (int(row[k]) for k in ("seconds", "seed", "both"))
        require((seconds, seed) in expected and on in (0, 1), "unexpected control")
        key = (seconds, seed, on)
        require(key not in raw, "duplicate control")
        base.check(
            row, actor_sha256=texts[on], forecast_sha256=DIGEST, n=str(BUDGET[seconds])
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
            and 0 < values["simc_executioner_fraction"] <= 1
            and values["simc_executioner_fraction"]
            <= values["simc_executioner_mean_stacks"]
            <= 5,
            "invalid aura",
        )
        require(
            values["simc_auto_attack_mh_per_s"] == values["simc_auto_attack_oh_per_s"],
            "desynchronized weapons",
        )
        for a in ACTIONS:
            rate, amount = values[f"simc_{a}_per_s"], values[f"simc_{a}_dps"]
            count = rate * seconds * BUDGET[seconds]
            require(
                abs(count - round(count)) < 1e-6
                and (
                    (rate > 0 and amount > 0)
                    or (a == "rampage" and rate == amount == 0)
                ),
                "invalid count",
            )
        total = fsum(values[f"simc_{a}_dps"] for a in ACTIONS)
        require(
            isclose(total, values["simc_dps"], rel_tol=0, abs_tol=1e-7),
            "damage accounting",
        )
        raw[key] = values
    require(len(raw) == 2 * len(expected), "incomplete pairs")
    pairs = {s: [] for s in BUDGET}
    for s, seed in plan():
        a, b = raw[s, seed, 0], raw[s, seed, 1]
        # Observed property of these two specific toggles. A change in the
        # action law or stream invalidates the source-specific attribution.
        for k in METRICS:
            if k not in (
                "simc_dps",
                "simc_se",
                "simc_bloodthirst_dps",
                "simc_raging_blow_dps",
            ):
                require(a[k] == b[k], f"changed {k} at seed {seed}")
        for k in ("simc_bloodthirst_dps", "simc_raging_blow_dps"):
            require(a[k] <= b[k] <= 1.2 * a[k], "unexpected strike damage")
        if a["simc_rampage_per_s"] == 0:
            require(
                a["simc_bloodthirst_dps"] == b["simc_bloodthirst_dps"],
                "Scent without Rampage",
            )
        pairs[s].append((a, b))
    return pairs


def estimate(sample):
    return mean(sample), stdev(sample) / sqrt(len(sample))


def gain(pairs, field="simc_dps"):
    # Ratio of the two pooled means. Each independent pair contributes
    # one residual. Retain the covariance with the baseline denominator.
    data = [(a["simc_dps"], b[field] - a[field]) for a, b in pairs]
    scale = mean(x for x, _ in data)
    g = mean(y for _, y in data) / scale
    _, se = estimate([(y - g * x) / scale for x, y in data])
    return 100 * g, 100 * se


def summary(pairs):
    results = {
        "gain_pp": gain(pairs),
        "bt_pp": gain(pairs, "simc_bloodthirst_dps"),
        "rb_pp": gain(pairs, "simc_raging_blow_dps"),
    }
    for label, field, idx, factor in [
        ("base", "simc_dps", 0, 1),
        ("both", "simc_dps", 1, 1),
        ("rampage_per_1000", "simc_rampage_per_s", 0, 1000),
        ("execute_per_1000", "simc_execute_per_s", 0, 1000),
        ("rampage_dps", "simc_rampage_dps", 0, 1),
    ]:
        results[label] = estimate([p[idx][field] * factor for p in pairs])
    return results


def show(predictions, blocks):
    a, b = predictions
    print("Rust")
    for field in ("dps", "bt_dps", "rb_dps"):
        print(
            field,
            a[field],
            b[field],
            100 * (float(b[field]) - float(a[field])) / float(a["dps"]),
        )
    print(
        "Rampage/1000s",
        1000 * float(b["rampage_per_s"]),
        "Execute/1000s",
        1000 * float(b["execute_per_s"]),
    )
    estimates = {}
    for seconds, pairs in blocks.items():
        result = estimates[seconds] = summary(pairs)
        print(
            "SimC",
            seconds,
            "elapsed",
            fsum(v["elapsed_s"] for pair in pairs for v in pair),
        )
        print(
            "Rampage casts",
            round(
                result["rampage_per_1000"][0]
                * 0.001
                * BUDGET[seconds]
                * seconds
                * PAIRS
            ),
        )
        print("relative gap pct", 100 * (float(b["dps"]) / result["both"][0] - 1))
        for action, key in [
            ("auto_attack_mh", "auto"),
            ("bloodthirst", "bt"),
            ("raging_blow", "rb"),
            ("rampage", "rampage"),
            ("whirlwind", "ww"),
            ("execute", "execute"),
            ("slayers_strike", "slayer"),
        ]:
            observed = mean(p[1][f"simc_{action}_dps"] for p in pairs)
            if key == "auto":
                observed += mean(p[1]["simc_auto_attack_oh_dps"] for p in pairs)
            print("DPS gap", key, float(b[f"{key}_dps"]) - observed)
    low, high = estimates.values()
    estimates["long-short"] = {
        k: (high[k][0] - low[k][0], sqrt(low[k][1] ** 2 + high[k][1] ** 2))
        for k in high
    }
    print("M70 metric mean standard_error lower95 upper95")
    for s, values in estimates.items():
        for key, (m, se) in values.items():
            # 15 df for each duration. Disjoint seeds between durations.
            # Use the same conservative t quantile for the contrast.
            d = 2.13145 * se
            print(s, key, *(f"{v:.8f}" for v in (m, se, m - d, m + d)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--simc", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", type=Path, metavar="NEW_CSV")
    mode.add_argument("--check", type=Path, metavar="CSV")
    args = parser.parse_args()
    if args.simc and not args.run:
        parser.error("--simc requires --run")
    forecasts = frozen(args.folder)
    if args.run:
        run(args.folder, args.run, (args.simc or base.SIMC).resolve())
    show(forecasts, audit(args.run or args.check or args.folder / "paired/sample.csv"))


if __name__ == "__main__":
    main()
