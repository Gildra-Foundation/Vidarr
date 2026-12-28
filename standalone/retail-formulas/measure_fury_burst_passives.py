"""Check Strength of the Mountain and Conductivity during manual Fury cooldowns.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both sets of predictions
before external verification. Use --check FOLDER for a fully offline audit.
"""

from functools import partial

import measure_fury_cooldowns as study
import measure_fury_passives as passives
import measure_fury_snap as snap
import verify_fury_burst_passives as verify
import verify_fury_rotation as base


class BurstPassiveSeries(snap.SnapSeries):
    flags = passives.SERIES.flags


SERIES = BurstPassiveSeries(
    "burst-passives",
    __file__,
    verify,
    extra=snap.SERIES.extra.union(snap.SERIES.flags),
    metrics=snap.SERIES.metrics,
    additional_damage=snap.SERIES.additional_damage,
    check_predictions=partial(passives.check_predictions, burst=True),
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)
gains = passives.gains
rate_drift = passives.rate_drift


def component_gains(cases):
    """Compare direct and periodic damage separately in each matched quartet."""
    for health in study.cd.HEALTH:
        for profile in base.PROFILES:
            prior = cases[health, profile, "thane", 0, 0]
            strength = cases[health, profile, "thane", 1, 0]
            conductivity = cases[health, profile, "thane", 0, 1]
            for name, source, after in (
                ("bt", "bloodthirst", strength),
                ("bloodbath", "bloodbath", strength),
                ("bloodbath_dot", "bloodbath_dot", strength),
                ("rampage", "rampage", strength),
                ("lightning", "lightning", conductivity),
            ):
                model_key = name + "_dps"
                simc_key = "simc_" + source + "_dps"
                yield (
                    health,
                    profile,
                    name,
                    100 * (after[model_key] / prior[model_key] - 1),
                    100 * (after[simc_key] / prior[simc_key] - 1),
                )


def show(records, cases):
    passives.show(records, cases)
    print(
        "Прирост DPS отдельных составляющих при выборе одного таланта, модель / SimC."
    )
    for health, profile, name, model, observed in component_gains(cases):
        detail = ""
        if name == "lightning":
            low, high = [
                100 * (passives.bolt_factor(profile, active) - 1)
                for active in (False, True)
            ]
            detail = f"  без Recklessness {low:+.5f}%, при активном бафе {high:+.5f}%"
        print(f"{health}% {profile}  {name}  {model:+.5f}% / {observed:+.5f}%{detail}")


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
