"""Only after a frozen prediction. All ratios use complete paired seeds."""

import csv
import hashlib
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COLD = ROOT.parents[2] / "cold"
CONTROL = COLD / "paired/sample.csv"
MATRIX = COLD / "ticks/resolution/cold-2-2-15.csv"
MODES = ("precise", "ms", "queue", "retry")
BASE = 2520 * 0.405 * 1.22 * 1.2 * (1 + 100 / 5400) * (1.05 + 600 / 4600)
BONUS = 0.014 * (8 + 1000 / 46 + 15)
SOURCES = (
    "white_dps",
    "blood_dps",
    "blow_dps",
    "execute_dps",
    "rampage_dps",
    "clap_dps",
    "lightning_dps",
    "whirlwind_dps",
    "gushing_dps",
)
COUNT = 16
DURATION = 1200
T95 = 2.13145


def require(condition, label):
    if not condition:
        raise ValueError(label)


def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def hybrid(path):
    rows = read(path)
    require(
        [(r["timing"], int(r["seed"]), int(r["groups"]), int(r["both"])) for r in rows]
        == [
            (m, 6250011 + 1021 * i, 96, b)
            for m in MODES
            for i in range(COUNT)
            for b in (0, 1)
        ],
        "hybrid settings",
    )
    out = {m: [] for m in MODES}
    for r in rows:
        mode = r.pop("timing")
        f = {k: float(v) for k, v in r.items()}
        require(all(0 <= v < math.inf for v in f.values()), "invalid data")
        for key in ["dps", "se", "executes", "swings", "blood"]:
            require(f[key] > 0, key)
        for key in ["applications", "ticks", "enraged_ticks", "gushing_dps"]:
            require((f[key] > 0) == bool(f["both"]), key)
        require(
            f["enraged_ticks"] <= f["ticks"] <= 3 * f["applications"], "tick counts"
        )
        expected = BASE * (f["ticks"] + BONUS * f["enraged_ticks"]) / DURATION
        require(math.isclose(expected, f["gushing_dps"], rel_tol=1e-12), "payout")
        out[mode].append(f)
    return out


def archive():
    records = read(CONTROL)
    expected = [
        (1200, 180, 2950003 + 1009 * i, b) for i in range(COUNT) for b in (0, 1)
    ]
    require(
        [tuple(int(r[k]) for k in ("seconds", "n", "seed", "both")) for r in records]
        == expected,
        "archive settings",
    )
    return [
        dict(
            dps=float(r["simc_dps"]),
            rampage=DURATION * float(r["simc_rampage_per_s"]),
            blow=DURATION * float(r["simc_raging_blow_per_s"]),
            clap=DURATION * float(r["simc_thunder_clap_per_s"]),
            white_dps=float(r["simc_auto_attack_mh_dps"])
            + float(r["simc_auto_attack_oh_dps"]),
            blood_dps=float(r["simc_bloodthirst_dps"]),
            blow_dps=float(r["simc_raging_blow_dps"]),
            execute_dps=float(r["simc_execute_dps"]),
            rampage_dps=float(r["simc_rampage_dps"]),
            clap_dps=float(r["simc_thunder_clap_dps"]),
            lightning_dps=sum(
                float(r["simc_lightning_strike_" + x + "_dps"])
                for x in ("execute", "raging_blow", "thunder_clap")
            ),
            whirlwind_dps=float(r["simc_whirlwind_dps"]),
            executes=DURATION * float(r["simc_execute_per_s"]),
            blood=DURATION * float(r["simc_bloodthirst_per_s"]),
            swings=DURATION
            * (
                float(r["simc_auto_attack_mh_per_s"])
                + float(r["simc_auto_attack_oh_per_s"])
            ),
            applications=DURATION * float(r["simc_gushing_per_s"]),
            ticks=DURATION * float(r["simc_gushing_effective_ticks_per_s"]),
            gushing_dps=float(r["simc_gushing_dps"]),
        )
        for r in records
    ]


def metrics(rows):
    for r in rows:
        require(
            math.isclose(math.fsum(r[k] for k in SOURCES), r["dps"], rel_tol=1e-10),
            "damage total",
        )
    before, after = rows[::2], rows[1::2]
    base = [r["dps"] for r in before]
    dps = [r["dps"] for r in after]
    ticks = [r["ticks"] for r in after]
    wound = [r["gushing_dps"] for r in after]
    ones = [1.0] * COUNT
    times = [DURATION] * COUNT
    emit = {}

    def metric(name, y, x, offset=0.0, scale=1.0):
        q = math.fsum(y) / math.fsum(x)
        residual = [a - q * b for a, b in zip(y, x, strict=True)]
        se = statistics.stdev(residual) / (math.sqrt(COUNT) * statistics.mean(x))
        emit[name] = (scale * (q - offset), scale * se)

    metric("base_dps", base, ones)
    metric("both_dps", dps, ones)
    metric("gain_pct", dps, base, 1, 100)
    metric("wound_gain_pp", wound, base, 0, 100)
    metric("wound_dps", wound, ones)
    metric("per_tick", [v * DURATION for v in wound], ticks)
    # The archived paired rows have only aggregate damage. The nominal
    # expected crit factor produces an equivalent, not observed, exposure.
    metric(
        "implied_enraged_pct",
        [v * DURATION / BASE for v in wound],
        ticks,
        1,
        100 / BONUS,
    )
    if "enraged_ticks" in after[0]:
        metric("enraged_pct", [r["enraged_ticks"] for r in after], ticks, 0, 100)
        require(
            math.isclose(
                emit["enraged_pct"][0], emit["implied_enraged_pct"][0], rel_tol=1e-12
            ),
            "exposure",
        )
    for source in SOURCES[:-1]:
        metric(source, [r[source] for r in after], ones)
    for key in (
        "executes",
        "blood",
        "swings",
        "rampage",
        "blow",
        "clap",
        "applications",
        "ticks",
    ):
        metric(key + "_per_s", [r[key] for r in after], times)
    return emit


def matrix():
    cases = [
        r
        for r in read(MATRIX)
        if (r["profile"], r["branch"]) == ("low", "thane")
        and r["cold_steel"] == r["bloodborne"]
    ]
    require([r["cold_steel"] for r in cases] == ["0", "1"], "old matrix")
    base, r = cases
    ticks = float(r["gushing_effective_ticks_per_s"])
    dps = float(r["gushing_dps"])
    return {
        "base_dps": float(base["dps"]),
        "both_dps": float(r["dps"]),
        "gain_pct": 100 * (float(r["dps"]) / float(base["dps"]) - 1),
        "wound_dps": dps,
        "per_tick": dps / ticks,
        "implied_enraged_pct": 100 * (dps / ticks / BASE - 1) / BONUS,
        "ticks_per_s": ticks,
        "applications_per_s": float(r["gushing_per_s"]),
    }


def check(path):
    prediction = hybrid(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    require(
        digest == (ROOT / "forecast.sha256").read_text().split()[0], "changed forecast"
    )
    ref = metrics(archive())
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("mode metric mean se half95 delta_to_archive delta_half95".split())

    def row(mode, key, value, se=None):
        def fmt(x):
            return "" if x is None else f"{x:.10f}"

        delta = half = None
        if key in ref and mode != "archive":
            expected, err = ref[key]
            delta = value - expected
            half = T95 * math.hypot(err, se or 0.0)
        writer.writerow(
            [
                mode,
                key,
                fmt(value),
                fmt(se),
                fmt(None if se is None else T95 * se),
                fmt(delta),
                fmt(half),
            ]
        )

    for key, (x, se) in ref.items():
        row("archive", key, x, se)
    for key, x in matrix().items():
        row("matrix", key, x)
    for mode, cases in prediction.items():
        data = metrics(cases)
        for key, (x, se) in data.items():
            row(mode, key, x, se)
        # Replacing frequency first fixes the order of the product decomposition.
        freq = (data["ticks_per_s"][0] - ref["ticks_per_s"][0]) * ref["per_tick"][0]
        amount = data["ticks_per_s"][0] * (data["per_tick"][0] - ref["per_tick"][0])
        require(
            math.isclose(
                freq + amount, data["wound_dps"][0] - ref["wound_dps"][0], abs_tol=1e-10
            ),
            "decomposition",
        )
        row(mode, "frequency_effect_dps", freq)
        row(mode, "tick_effect_dps", amount)

    # Paired sensitivity within Rust. These are differences between modes,
    # not comparisons against the archive or independent seed families.
    for a, b in zip(MODES, MODES[1:]):
        left = prediction[a][1::2]
        right = prediction[b][1::2]
        for key in ("dps", "clap_dps", "blood_dps", "lightning_dps", "gushing_dps"):
            delta = [r[key] - l[key] for l, r in zip(left, right, strict=True)]
            row(
                f"{b}-minus-{a}",
                f"paired_{key}",
                statistics.mean(delta),
                statistics.stdev(delta) / math.sqrt(COUNT),
            )


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "forecast.csv")
