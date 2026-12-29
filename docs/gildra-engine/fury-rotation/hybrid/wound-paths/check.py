"""Reprice 88 cells per full Thane build using their static base stats only."""

from pathlib import Path
import csv
import math
import sys

CASES = {"112285": (1, 0), "117382": (1, 1), "117394": (0, 0), "118833": (0, 1)}
SEEDS = [(809657, 256), (7001251, 1024)]
ROOT = Path(__file__).resolve().parent


def require(condition, name):
    if not condition:
        raise ValueError(name)


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def amount(c):
    # Positive AP rounds half upwards, after main-hand truncation.
    ap = math.floor(
        float(c["strength"]) * 1.03
        + math.trunc(6 * float(c["weapon_dps"])) * 1.03
        + 0.5
    )
    mode = int(c["mode"])
    crit = min(1.0, float(c["crit"]) + 0.2 * bool(mode & 2))
    multiplier = 1.04 if c["profile"] == "Mid2" else 1.0
    mastery = 1.0 + 0.014 * float(c["mastery"]) * bool(mode & 1)
    return (
        ap
        * 0.405
        * 1.22
        * 1.06
        * 1.2
        * (1.0 + 0.2 * bool(mode & 4))
        * mastery
        * (1.0 + float(c["versatility"]))
        * (1.0 + crit * multiplier)
    )


def control(rows, forecast, seed, groups):
    keys = ("profile", "case", "seed", "groups")
    values = tuple(forecast[k] for k in keys)
    profile, case, s, n = values
    require((int(s), int(n)) == (seed, groups), values)
    avatar, snap = CASES[case]
    require((int(forecast["avatar"]), int(forecast["snap"])) == (avatar, snap), values)
    require(
        float(forecast["avatar_casts"]) == 3 * avatar
        and float(forecast["reck_casts"]) == 3,
        values,
    )
    cells = [c for c in rows if tuple(c[k] for k in keys) == values]
    require(
        [(int(c["stack"]), int(c["mode"])) for c in cells]
        == [(i, m) for i in range(11) for m in range(8)],
        values,
    )
    weights = [float(c["ticks"]) for c in cells]
    require(all(math.isfinite(w) and w >= 0 for w in weights), values)
    total = math.fsum(weights)
    require(0 < total <= 3 * float(forecast["applications"]), values)
    exposure = [
        math.fsum(weights[i] for i in range(88) if i & bit) for bit in (1, 2, 4)
    ]
    require(all(0 < w < total for w in exposure), values)
    damage = math.fsum(amount(c) * w for c, w in zip(cells, weights, strict=True))
    dps = damage / 120
    actual = float(forecast["gushing_dps"])
    require(math.isclose(dps, actual, rel_tol=1e-12), values)
    return (
        profile,
        case,
        seed,
        groups,
        avatar,
        snap,
        *[f"{v:.9f}" for v in [total, *exposure, damage / total, dps, actual]],
        f"{abs(actual-dps):.3g}",
    )


def check(src):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        "profile case seed groups manual_avatar snap ticks enraged reck avatar per_tick reconstructed_dps rust_dps delta_dps".split()
    )
    for seed, groups in SEEDS:
        forecasts = read(src / f"forecast-{seed}.csv")
        cells = read(src / f"cells-{seed}.csv")
        require(
            [(f["profile"], f["case"]) for f in forecasts]
            == [(p, c) for p in ("Mid1", "Mid2") for c in CASES],
            "cases",
        )
        require(len(cells) == 8 * 88, "count")
        for f in forecasts:
            writer.writerow(control(cells, f, seed, groups))
    times = read(src / "time.csv")
    require(
        [
            (int(t["seed"]), int(t["groups"]), int(t["workers"]), t["mode"])
            for t in times
        ]
        == [
            (s, n, w, m)
            for s, n in SEEDS
            for w, m in ((2, "plain"), (2, "audit"), (1, "audit"))
        ],
        "time rows",
    )
    require(
        all(
            0 < float(t[k]) < math.inf
            for t in times
            for k in ("wall_s", "user_s", "rss_kib")
        ),
        "timing",
    )


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "runs")
