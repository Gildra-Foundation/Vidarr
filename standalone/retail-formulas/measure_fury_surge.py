"""Check Storm Surge with either Snap Induction or Flashing Skies.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both sets of predictions
before external verification. Use --check FOLDER for a fully offline audit.
"""

from functools import partial
from statistics import mean

from check_rotation_report import require
import measure_fury_cooldowns as study
import measure_fury_snap as snap
import verify_fury_rotation as base
import verify_fury_surge as verify

CHOICES = {1: "Snap Induction", 0: "Flashing Skies"}


def thunder(values, reference=False):
    """The two parent attacks share a cooldown. Their child bolts are separate."""
    names = (
        ("simc_thunder_clap", "simc_thunder_blast") if reference else ("tc", "blast")
    )
    rate = sum(float(values[name + "_per_s"]) for name in names)
    direct = sum(float(values[name + "_dps"]) for name in names)
    return rate, direct


def check_predictions(frozen):
    for key, row in frozen.items():
        _, profile, _, choice, surge = key
        base.check(row, flashing_skies=str(1 - choice))
        # Static haste, no resets. Avatar #10 doubles shared recovery
        # while active. Bound the total stationary cast rate even if
        # the priority policy could consume every cooldown immediately.
        haste = 1 + base.PROFILES[profile][1][2] / 4400
        available = 1 + surge * float(row["avatar_uptime"])
        rate, _ = thunder(row)
        require(rate * 6 / haste <= available + 3e-8, f"{key} shared cooldown")


class SurgeSeries(snap.SnapSeries):
    flags = ("snap_induction", "storm_surge")

    def check(self, data, branch, control, label, reference=False):
        super().check(data, branch, control, label, reference)
        if not reference:
            delay = data["thunder_wait_rounding"]
            require(
                0 <= delay <= data["idle"] + 1e-8
                and (control.storm_surge or delay == 0),
                f"{label} Thunder wait rounding",
            )


SERIES = SurgeSeries(
    "surge",
    __file__,
    verify,
    extra=snap.SERIES.extra.union({"flashing_skies", "thunder_wait_rounding"}),
    metrics=snap.SERIES.metrics,
    additional_damage=snap.SERIES.additional_damage,
    check_predictions=check_predictions,
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)


def pairs(cases):
    for health in study.cd.HEALTH:
        for profile in base.PROFILES:
            for choice, name in CHOICES.items():
                key = health, profile, "thane", choice
                yield health, profile, name, cases[*key, 0], cases[*key, 1]


def gains(cases):
    """Each pair differs only by Storm Surge."""
    for health, profile, name, prior, current in pairs(cases):
        predicted = 100 * (current["dps"] / prior["dps"] - 1)
        observed = 100 * (current["simc_dps"] / prior["simc_dps"] - 1)
        yield health, profile, name, predicted, observed


def show(records, cases):
    for record in records:
        print(f"{record['file']}  {record['seconds']} с  {record['max_rss_kib']} КиБ")
    print(
        "Стационарная модель / SimC. Для Thunder Clap и Thunder Blast показаны суммарные применения и прямой урон без молний."
    )
    for (health, profile, _, choice, surge), r in cases.items():
        rate, direct = thunder(r)
        observed, amount = thunder(r, True)
        print(
            f"{health}% {profile} {CHOICES[choice]}{' + Storm Surge' if surge else ''}"
            f"  DPS {r['dps']:.1f}/{r['simc_dps']:.1f} ({r['error_pct']:+.4f}%)"
            f"  применений/мин {rate*60:.4f}/{observed*60:.4f}"
            f"  прямой DPS {direct:.2f}/{amount:.2f}"
            f"  DPS молний {r['lightning_dps']:.2f}/{r['simc_lightning_dps']:.2f}"
            f"  время Avatar {r['avatar_uptime']:.3%}/{r['simc_avatar_uptime']:.3%}"
            f"  отсрочка Rust при округлении {1000*r['thunder_wait_rounding']:.6f} с на 1000 с"
        )
    errors = [abs(r["error_pct"]) for r in cases.values()]
    print(f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%")
    differences = []
    for health, profile, name, prediction, reference in gains(cases):
        differences.append(abs(prediction - reference))
        print(
            f"{health}% {profile} {name} + Storm Surge  {prediction:+.4f}% / {reference:+.4f}%"
            f"  {prediction - reference:+.4f} п.п."
        )
    print(
        f"Средняя абсолютная ошибка прироста {mean(differences):.5f} п.п.,"
        f" максимум {max(differences):.5f} п.п."
    )


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
