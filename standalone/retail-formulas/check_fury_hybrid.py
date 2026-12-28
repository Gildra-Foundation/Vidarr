"""Audit one frozen Rust hybrid forecast against two archived Thane controls.

No model or simulator is run. Read and verify the forecast first. The analytic
solution is a fixed comparator; M70 is another estimate with its own sampling
uncertainty. Only DPS has standard errors in the forecast format.
"""

import argparse
from dataclasses import dataclass
from functools import cache
from math import cos, inf, isfinite, pi, sin, sqrt, tan
from pathlib import Path
from statistics import mean

from check_rotation_report import DEFAULT, number, require, rows
import measure_fury_storm_power as storm
from measure_fury_sudden import manifest
from verify_fury_cooldowns import ITERATIONS, SECONDS

FILE = "hybrid.csv"
PAIRS = [(h, p) for h in (100, 15) for p in ("low", "high")]
CASES = [(*pair, power) for pair in PAIRS for power in (0, 1)]
SETTINGS = ("seed", "batches", "warmup", "cycles")
INTEGERS = (*SETTINGS, "steps")
METRICS = (
    "lightning_dps",
    "avatar_uptime",
    "power_procs_per_s",
    "storm_procs_per_s",
    "generated",
    "refunded",
    "spent",
    "wasted",
)
COLUMNS = {"profile", "health", "power", *INTEGERS, "dps", "se", *METRICS}


def read(folder):
    (record,) = manifest(folder, [], FILE)
    predictions = {}
    for row in rows((folder / FILE).read_bytes(), FILE, COLUMNS):
        key = int(row["health"]), row["profile"], int(row["power"])
        require(
            key in CASES and key not in predictions, f"{key} unknown or duplicate case"
        )
        r = {k: int(row[k]) for k in INTEGERS}
        r.update({k: number(row[k], k) for k in ("dps", "se", *METRICS)})
        require(
            min(r.values()) >= 0
            and r["dps"] > 0
            and r["avatar_uptime"] <= 1
            and r["lightning_dps"] <= r["dps"],
            f"{key} metric bounds",
        )
        require(
            2 <= r["batches"] < 2**32
            and r["seed"] < 2**64
            and min(r["warmup"], r["cycles"]) >= 1
            and r["steps"] >= r["batches"] * (r["warmup"] + r["cycles"]),
            f"{key} invalid sampling budget",
        )
        require(
            key[2] or r["power_procs_per_s"] == 0, f"{key} unexpected Burst of Power"
        )
        predictions[key] = r
    require(predictions.keys() == set(CASES), "missing hybrid cases")
    require(
        len({tuple(r[k] for k in SETTINGS) for r in predictions.values()}) == 1,
        "mixed settings",
    )
    return record, predictions


def archive():
    # This offline auditor checks the original manifests, actor hashes,
    # seed, target duration, direct damage decomposition and resource flows.
    records, old = storm.audit(DEFAULT / "storm-power")
    analytical = {}
    external = {}
    for (h, p, branch, flag), r in old.items():
        require(branch == "thane", "unexpected branch")
        key = h, p, flag
        analytical[key] = dict(dps=r["dps"], se=0.0)
        external[key] = dict(dps=r["simc_dps"], se=r["simc_se"], batches=ITERATIONS)
        for k in METRICS:
            source = "avatar_procs_per_s" if k == "storm_procs_per_s" else k
            analytical[key][k] = r[source]
            if f"simc_{source}" in r:
                external[key][k] = r[f"simc_{source}"]
    return records, analytical, external


@cache
def critical(n, margins):
    """Two-sided 95% Student multiplier, Bonferroni for one contrast.

    With x = sqrt(df) tan(theta) the central t mass is the integral of
    cos(theta) ** (df-1), normalized by the integral up to pi/2. Evaluate
    both by integration by parts. Cap df conservatively for very large n.
    """
    require(n >= 2 and margins in (1, 2, 4), "invalid interval")
    df = min(n - 1, 4096)
    low, high = 0.0, pi / 2
    for _ in range(52):
        angle = (low + high) / 2
        s, c = sin(angle), cos(angle)
        area, total = (angle, pi / 2) if df % 2 else (s, 1.0)
        for k in range(2 if df % 2 else 3, df, 2):
            area = ((k - 1) * area + s * c ** (k - 1)) / k
            total *= (k - 1) / k
        if area / total < 1 - 0.05 / margins:
            low = angle
        else:
            high = angle
    return sqrt(df) * tan(high)


def bounds(r, margins):
    center = r["dps"]
    half = critical(r["batches"], margins) * r["se"] if "batches" in r else 0.0
    return max(0.0, center - half), center + half


def ratio(a, b):
    return 100 * (a / b - 1) if b > 0 else inf


def relative(a, b, margins):
    lo, hi = bounds(a, margins)
    lower, upper = bounds(b, margins)
    return ratio(a["dps"], b["dps"]), ratio(lo, upper), ratio(hi, lower)


@dataclass(frozen=True)
class Difference:
    value: float
    low: float
    high: float

    @property
    def resolved(self):
        return isfinite(self.low) and isfinite(self.high)

    @property
    def inside(self):
        return self.resolved and self.low <= 0 <= self.high


def compare(hybrid, other):
    require(hybrid.keys() == other.keys() == set(CASES), "unmatched controls")
    # No per-group covariance is stored. Bound ratios via simultaneous
    # marginal intervals without assuming independent paired estimates.
    margins = 2 if "batches" in other[CASES[0]] else 1
    dps = {k: Difference(*relative(hybrid[k], other[k], margins)) for k in CASES}
    gains = {}
    for key in PAIRS:
        on, off = (*key, 1), (*key, 0)
        x, lo, hi = relative(hybrid[on], hybrid[off], 2 * margins)
        y, a, b = relative(other[on], other[off], 2 * margins)
        gains[key] = Difference(x - y, lo - b, hi - a)
    return dps, gains


def diagnostics(hybrid, other):
    # The archived M70 report has spent rage only. No SE was recorded
    # for component rates. Report deviations without significance claims.
    for field in METRICS:
        if field in other[CASES[0]]:
            keys = [k for k in CASES if k[2] or field != "power_procs_per_s"]
            scale = 100 if field == "avatar_uptime" else 1
            label = "avatar_uptime_pp" if scale == 100 else field
            yield label, {k: scale * (hybrid[k][field] - other[k][field]) for k in keys}


def summary(values):
    differences = [abs(v) for v in values]
    return len(differences), mean(differences), max(differences)


def display(label, hybrid, other):
    print(label)
    for metric, changes in zip(
        ("DPS_pct", "gain_pp"), compare(hybrid, other), strict=True
    ):
        for key, d in changes.items():
            print(metric, *key, f"{d.value:+.7f} [{d.low:+.7f}, {d.high:+.7f}]")
        n, mae, worst = summary(d.value for d in changes.values())
        inside = sum(d.inside for d in changes.values())
        unbounded = sum(not d.resolved for d in changes.values())
        print(
            metric,
            n,
            f"mean_abs={mae:.7f} max_abs={worst:.7f} inside95={inside}/{n} unbounded={unbounded}",
        )
    for field, values in diagnostics(hybrid, other):
        n, mae, worst = summary(values.values())
        print(
            field,
            n,
            f"mean_abs={mae:.9f} max_abs={worst:.9f} worst",
            *max(values, key=lambda k: abs(values[k])),
        )


def audit(folder, independent=None):
    record, hybrid = read(folder)
    if independent is not None:
        _, check = read(independent)
        require(
            check[CASES[0]]["seed"] != hybrid[CASES[0]]["seed"],
            "the independent run must have a different seed",
        )
        display("Повторный расчёт Rust с другим seed", hybrid, check)
    records, analytic, external = archive()
    params = hybrid[CASES[0]]
    print(*(f"{k}={params[k]}" for k in SETTINGS))
    print("health profile power DPS SE lo95 hi95 steps rage_balance_per_s")
    for key in CASES:
        r = hybrid[key]
        balance = r["generated"] + r["refunded"] - r["spent"] - r["wasted"]
        print(
            *key,
            *(f"{v:.6f}" for v in (r["dps"], r["se"], *bounds(r, 1))),
            r["steps"],
            f"{balance:+.8f}",
        )
    print("steps_total", sum(r["steps"] for r in hybrid.values()))
    print(
        "Разница с контролем. 95% интервалы условны для каждой разницы отдельно и учитывают только разброс выборок."
    )
    display("Аналитическое решение Rust", hybrid, analytic)
    display(
        f"Архив M70, {ITERATIONS} × {SECONDS} с. Из ресурсов доступен только расход ярости.",
        hybrid,
        external,
    )
    elapsed = float(record["seconds"])
    print("Гибридный Rust", elapsed, "с, пик RSS", record["max_rss_kib"], "КиБ")
    for label, group in [("Аналитика", records[:-1]), ("Проверка M70", records[-1:])]:
        seconds = sum(float(r["seconds"]) for r in group)
        peak = max(int(r["max_rss_kib"]) for r in group)
        print(
            f"{label} из архива {seconds:.6f} с, пик RSS {peak} КиБ, время архива / новое {seconds/elapsed:.4f}×"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, metavar="DIR")
    parser.add_argument("--independent", type=Path, metavar="DIR")
    args = parser.parse_args()
    audit(args.folder, args.independent)
