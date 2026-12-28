"""Measure Burst of Power with Flashing Skies and without active cooldowns.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both --power forecasts before
external verification. Use --check FOLDER to audit a bundle offline.
"""

from functools import partial
from math import isclose
from statistics import mean

from check_rotation_report import require
import measure_fury_blast as blast
import measure_fury_cooldowns as study
import verify_fury_power as verify
import verify_fury_rotation as base

POWER = {
    "power_procs_per_s",
    "power_consumed_per_s",
    "power_wasted_per_s",
    "power_expired_per_s",
    "power_uptime",
    "power_rage_per_s",
}
OBSERVED = {
    "simc_power_" + name
    for name in (
        "procs_per_s",
        "starts_per_s",
        "refreshes_per_s",
        "overflow_events_per_s",
        "wasted_per_s",
        "expire_events_per_s",
        "uptime",
        "consumed_per_s_with_warmup",
        "rage_per_s_with_warmup",
        "consumed_lower_per_s",
        "consumed_upper_per_s",
        "expired_lower_per_s",
        "expired_upper_per_s",
    )
}


def check_prediction(data, label):
    # A guaranteed bolt and a simultaneous random bolt have a single
    # 100 ms ICD. P(at least one) = 2p - p², not 2p. The total bolt
    # frequency rounds to eight places, Blast to nine and power to twelve.
    procs = data["power_procs_per_s"]
    expected = 0.15 * data["lightning_per_s"] - 0.15**2 * 0.325 * data["blast_per_s"]
    require(
        abs(procs - expected) <= 7.6e-10
        and 0 < data["power_uptime"] <= min(1, 15 * procs + 8.1e-12),
        f"{label} Burst of Power probability or uptime",
    )
    consumed = data["power_consumed_per_s"]
    require(
        0 < consumed <= data["bt_per_s"] + 5.1e-9
        and abs(
            2 * procs
            - consumed
            - data["power_wasted_per_s"]
            - data["power_expired_per_s"]
        )
        <= 2.6e-12
        and abs(data["power_rage_per_s"] - 2 * consumed) <= 1.6e-12,
        f"{label} Burst of Power stacks or rage",
    )


def check_reference(data, label):
    procs = data["simc_power_procs_per_s"]
    starts = data["simc_power_starts_per_s"]
    refreshes = data["simc_power_refreshes_per_s"]
    # Two stacks on every trigger make every refresh an overflow.
    # A second simultaneous bolt cannot start another buff on that cast.
    doubles = (
        data["simc_lightning_strike_thunder_blast_per_s"]
        - data["simc_thunder_blast_per_s"]
    )
    require(
        0 < starts <= procs <= data["simc_lightning_per_s"] - doubles + 1e-10
        and isclose(procs, starts + refreshes)
        and isclose(refreshes, data["simc_power_overflow_events_per_s"])
        and refreshes - 1e-10
        <= data["simc_power_wasted_per_s"]
        <= 2 * refreshes + 1e-10
        and data["simc_power_expire_events_per_s"] <= starts + 1e-10
        and 0 < data["simc_power_uptime"] <= min(1, 15 * procs + 1e-10),
        f"{label} Burst of Power grants",
    )
    consumed = data["simc_power_consumed_per_s_with_warmup"]
    require(
        consumed > 0
        and isclose(data["simc_power_rage_per_s_with_warmup"], 2 * consumed),
        f"{label} Burst of Power rage",
    )
    for k, expected in verify.bounds(data).items():
        require(abs(data[k] - expected) <= 1e-10, f"{label} {k}")


class PowerSeries(blast.BlastSeries):
    flags = ("burst_of_power",)

    def check(self, data, branch, control, label, reference=False):
        super().check(data, branch, control, label, reference)
        if not reference:
            base.check(data, thunder_blast=1, flashing_skies=1)
        if not control.burst_of_power:
            fields = OBSERVED if reference else POWER
            require(
                all(data[k] == 0 for k in fields), f"{label} unexpected Burst of Power"
            )
        elif reference:
            check_reference(data, label)
        else:
            check_prediction(data, label)


SERIES = PowerSeries(
    "power",
    __file__,
    verify,
    extra=frozenset(blast.SERIES.flags).union(POWER),
    metrics=frozenset(OBSERVED),
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)


def gains(cases):
    for health in study.cd.HEALTH:
        for profile in base.PROFILES:
            prior = cases[health, profile, "thane", 0]
            current = cases[health, profile, "thane", 1]
            predicted = 100 * (current["dps"] / prior["dps"] - 1)
            observed = 100 * (current["simc_dps"] / prior["simc_dps"] - 1)
            yield health, profile, predicted, observed


def show(records, cases):
    for record in records:
        print(f"{record['file']}  {record['seconds']} с  {record['max_rss_kib']} КиБ")
    print(
        "Стационарная модель / SimC. Частоты в минуту. Расход в SimC указан с прогревом."
    )
    for (health, profile, _, power), r in cases.items():
        print(
            f"{health}% {profile} Burst of Power={power}  DPS {r['dps']:.1f}/{r['simc_dps']:.1f} ({r['error_pct']:+.4f}%)"
            f"  время {r['power_uptime']:.4%}/{r['simc_power_uptime']:.4%}"
            f"  срабатывания {60*r['power_procs_per_s']:.5f}/{60*r['simc_power_procs_per_s']:.5f}"
            f"  расход {60*r['power_consumed_per_s']:.5f}/{60*r['simc_power_consumed_per_s_with_warmup']:.5f}"
        )
    errors = [abs(r["error_pct"]) for r in cases.values()]
    print(f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%")
    differences = []
    for health, profile, prediction, reference in gains(cases):
        differences.append(abs(prediction - reference))
        print(
            f"{health}% {profile} + Burst of Power  {prediction:+.4f}% / {reference:+.4f}%"
            f"  {prediction-reference:+.4f} п.п."
        )
    print(
        f"Средняя абсолютная ошибка прироста {mean(differences):.5f} п.п.,"
        f" максимум {max(differences):.5f} п.п."
    )


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
