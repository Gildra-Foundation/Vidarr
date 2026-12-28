"""Check Burst of Power with Flashing Skies and Avatar of the Storm.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both --storm-power forecasts
before external verification. Use --check FOLDER for a fully offline audit.
"""

from functools import partial

from check_rotation_report import require
import measure_fury_avatar_storm as storm
import measure_fury_avatar_storm_full as full
import measure_fury_cooldowns as study
import measure_fury_power as power
import verify_fury_rotation as base
import verify_fury_storm_power as verify


def check_predictions(frozen):
    for (health, profile, branch, _), row in frozen.items():
        base.check(row, capacitance="0", avatar_of_the_storm="1")
        # Use the full series' (Capacitance, Avatar of the Storm) key on
        # each row separately, so neither half of a pair masks the other.
        full.check_predictions({(health, profile, branch, 0, 1): row})


def check_power(data, label):
    # Flashing Skies adds one guaranteed bolt per Blast. The remainder
    # D = 0.325 * Blast_outside + 0.4225 * Blast_inside counts double
    # bolts even when the fraction of casts inside Avatar differs from
    # uptime. Both rolls see the pre-cast aura. Power has a shared 100 ms
    # ICD, so a double contributes 1-(1-p)^2 instead of 2p.
    doubles = data["blast_lightning_per_s"] - data["blast_per_s"]
    singles = data["lightning_per_s"] - 2 * doubles
    expected = 0.15 * singles + (1 - 0.85**2) * doubles
    procs = data["power_procs_per_s"]
    # Rounding: 0.15 * 5e-9 + 0.15² * (5e-10 + 5e-10) + 5e-13.
    require(
        abs(procs - expected) <= 7.74e-10
        and 0 < data["power_uptime"] <= min(1, 15 * procs + 8.1e-12),
        f"{label} conditional Burst of Power probability or uptime",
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


class StormPowerSeries(storm.AvatarSeries):
    flags = power.SERIES.flags

    def check(self, data, branch, control, label, reference=False):
        super().check(data, branch, control, label, reference)
        if not control.burst_of_power:
            fields = power.OBSERVED if reference else power.POWER
            require(
                all(data[k] == 0 for k in fields), f"{label} unexpected Burst of Power"
            )
        elif reference:
            power.check_reference(data, label)
        else:
            check_power(data, label)


SERIES = StormPowerSeries(
    "storm-power",
    __file__,
    verify,
    extra=full.SERIES.extra.union(full.SERIES.flags, power.POWER),
    metrics=full.SERIES.metrics.union(power.OBSERVED),
    check_predictions=check_predictions,
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)
gains = power.gains


def show(records, cases):
    print("Flashing Skies и Avatar of the Storm активны в обоих вариантах.")
    power.show(records, cases)


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
