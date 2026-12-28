"""Measure Anger Management at ranks 0–4 of Rampaging Berserker.

Use BINARY NEW_FOLDER [--simc PATH] or --check FOLDER for offline audit.
Compare both phases to their own Abandon or Berserker control without
Anger Management. SimC reports aggregate spends and cooldown uses, so
reduction and excess are bounds, not observed per-cast adjustments.
"""

from functools import partial
from statistics import mean

from check_rotation_report import DEFAULT, require
import measure_fury_abandon as abandon
import measure_fury_berserker as berserker
import measure_fury_cooldowns as study
import verify_fury_anger as verify

FIELDS = {"anger_reduction_per_s", "anger_excess_per_s"}
METRICS = {
    f"simc_anger_{name}_{side}_per_s"
    for name in ("reduction", "excess")
    for side in ("lower", "upper")
}


def check_resources(data, control, label, reference):
    berserker.check_resources(data, control, label, reference)
    # In this action list Recklessness comes first. At most one GCD
    # (1.5 s) plus one full Rampage reduction (4 s) can overshoot.
    prefix = "simc_" if reference else ""
    rate = data[prefix + "recklessness_per_s"]
    max_excess = 5.5 * rate
    if reference:
        for key, expected in verify.bounds(data, control).items():
            require(abs(data[key] - expected) <= 1e-10, f"{label} {key}")
        excess = data["simc_anger_excess_lower_per_s"]
    else:
        reduction = data["anger_reduction_per_s"]
        excess = data["anger_excess_per_s"]
        low, high = verify.reduction(data, control)
        # Gross spend rounds to 8 places, Recklessness to 9.
        require(
            low - 3e-10 <= reduction <= high + 3e-10
            and abs(90 * rate + excess - 1 - reduction) <= 4.51e-8,
            f"{label} Anger Management cost or cycle",
        )
    require(excess <= max_excess + 3e-9, f"{label} Anger Management excess")


class AngerSeries(berserker.BerserkerSeries):
    choices = {"berserker_rank": tuple(map(str, verify.TALENTS))}
    resource_check = staticmethod(check_resources)


SERIES = AngerSeries(
    "anger",
    __file__,
    verify,
    berserker.SERIES.extra.union(FIELDS),
    berserker.SERIES.metrics.union(METRICS),
    abandon.validate_extra,
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)


def gains(cases):
    _, zero = abandon.audit(DEFAULT / "abandon")
    _, ranked = berserker.audit(DEFAULT / "berserker")
    for key, row in cases.items():
        health, profile, branch, reck, avatar, rank = key
        if rank:
            prior = ranked[key]
            old = berserker.verify.Control(health, reck, avatar, rank)
        else:
            prior = zero[key[:-1]]
            old = abandon.verify.Control(health, reck, avatar)
        control = verify.Control(health, reck, avatar, rank)
        actor = verify.actor(profile, branch, control)
        require(
            actor.count("/134032:1") == 1
            and actor.replace("/134032:1", "")
            == abandon.verify.actor(profile, branch, old),
            "baseline actor mismatch",
        )
        expected = 100 * (row["dps"] / prior["dps"] - 1)
        actual = 100 * (row["simc_dps"] / prior["simc_dps"] - 1)
        yield health, profile, rank, expected, actual


def show(records, cases):
    for record in records:
        print(f"{record['file']}  {record['seconds']} с  {record['max_rss_kib']} КиБ")
    print(
        "Стационарная модель / SimC. Прирост от Anger Management при том же ранге Rampaging Berserker."
    )
    errors, changes = [], []
    for h, p, k, expected, actual in gains(cases):
        row = cases[h, p, "slayer", 1, 0, k]
        errors.append(abs(row["error_pct"]))
        changes.append(abs(expected - actual))
        print(
            f"{h}% {p} ранг {k}  DPS {row['dps']:.1f}/{row['simc_dps']:.1f} ({row['error_pct']:+.4f}%)"
            f"  Recklessness в минуту {60*row['recklessness_per_s']:.5f}/{60*row['simc_recklessness_per_s']:.5f}"
            f"  прирост {expected:+.4f}%/{actual:+.4f}% ({expected-actual:+.4f} п.п.)"
        )
    print(
        f"Средняя абсолютная ошибка DPS {mean(errors):.5f}%, максимум {max(errors):.5f}%"
    )
    print(
        f"Средняя абсолютная ошибка прироста {mean(changes):.5f} п.п., максимум {max(changes):.5f} п.п."
    )


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
