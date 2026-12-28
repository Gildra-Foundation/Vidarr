"""Measure Reckless Abandon, or audit a previously saved measurement.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both sets of predictions
before external verification. Use --check FOLDER for a fully offline audit.
"""

from functools import partial
from math import fsum, isclose

from check_rotation_report import require
import measure_fury_cooldowns as study
import verify_fury_abandon as verify

DAMAGE = ("bloodbath_dps", "crushing_blow_dps", "bloodbath_dot_dps")
RATES = ("bloodbath_per_s", "crushing_blow_per_s", "bloodbath_ticks_per_s")
EXTRA = frozenset((*DAMAGE, *RATES, "activation_rage_per_s", "activation_waste_per_s"))
OBSERVED = (
    frozenset(f"simc_{k}" for k in (*DAMAGE, *RATES, "bloodbath_dot_per_s"))
    | verify.RESOURCE_FIELDS
    | verify.DERIVED
)


def validate_extra(data, control, label, reference):
    prefix = "simc_" if reference else ""
    require(
        all(data[prefix + k] > 0 for k in (*DAMAGE, *RATES)),
        f"{label} missing replacement attack or bleed",
    )
    casts = data[prefix + "bloodbath_per_s"]
    ticks = data[prefix + "bloodbath_ticks_per_s"]
    if reference:
        # Count 113344 applications separately from periodic ticks. The
        # measurement can end before the last scheduled tick.
        require(
            isclose(casts, data["simc_bloodbath_dot_per_s"])
            and ticks <= 2 * casts + 1e-10,
            f"{label} bleed applications or ticks",
        )
        for key, expected in verify.activation(data, control=control).items():
            require(
                isclose(data[key], expected, rel_tol=0, abs_tol=1e-10), f"{label} {key}"
            )
    else:
        # Stationary, with DOT_EXTEND, no haste and a 6 s / 3 s bleed.
        require(abs(ticks - 2 * casts) <= 1.61e-9, f"{label} stationary bleed ticks")
        grant = data["activation_rage_per_s"]
        loss = data["activation_waste_per_s"]
        require(
            abs(grant - verify.GRANT * data["recklessness_per_s"]) <= 2.56e-8
            and grant <= data["generated"] + 5.51e-9
            and loss <= min(grant, data["wasted"] + 5.51e-9),
            f"{label} activation rage",
        )
    return fsum(data[prefix + k] for k in DAMAGE)


SERIES = study.Series("abandon", __file__, verify, EXTRA, OBSERVED, validate_extra)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)


def show(records, cases):
    study.show(records, cases)
    print("Модель / SimC. Потери ярости от активации ограничены с учётом прогрева.")
    for (health, profile, branch, _, avatar), r in cases.items():
        name = f"{health}% {profile} {branch}" + (" + Avatar" if avatar else "")
        print(
            f"{name}  ярость при активации до ограничения, ед./с {r['activation_rage_per_s']:.5f}/{r['simc_activation_rage_per_s']:.5f}"
            f"  потери/с {r['activation_waste_per_s']:.5f}/[{r['simc_activation_waste_lower_per_s']:.5f}, "
            f"{r['simc_activation_waste_upper_per_s']:.5f}]"
            f"  расход/с {r['spent']:.4f}/{r['simc_spent']:.4f}"
        )
        for ability, rate, dps in zip(
            ("Bloodbath", "Crushing Blow", "Тики Bloodbath"), RATES, DAMAGE, strict=True
        ):
            print(
                f"  {ability} в минуту {r[rate]*60:.3f}/{r['simc_'+rate]*60:.3f}"
                f"  DPS {r[dps]:.2f}/{r['simc_'+dps]:.2f}"
            )


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
