"""Check Slayer priorities with Reckless Abandon and Sudden Death.

Use BINARY NEW_FOLDER [--simc PATH] or --check FOLDER for offline verification.
"""

from functools import partial
from math import isclose

from check_rotation_report import require
import measure_fury_abandon as abandon
import measure_fury_cooldowns as study
import verify_fury_sudden as sudden
import verify_fury_sudden_abandon as verify


class SuddenAbandon(study.Series):
    arguments = ("--abandon", "--sudden", "--slayer-only")

    def execute_available(self, health):
        return True

    def check(self, data, branch, control, label, reference=False):
        super().check(data, branch, control, label, reference)
        prefix = "simc_" if reference else ""
        rate = data[prefix + "sd_per_s"]
        casts = data[prefix + "execute_per_s"]
        require(
            rate > 0 and 0 < data[prefix + "sd_uptime"] <= 1, f"{label} Sudden Death"
        )
        if reference:
            require(
                data["simc_sd_refresh_per_s"] < rate
                and isclose(
                    data["simc_execute_cost"] * casts, data["simc_execute_spend"]
                )
                and 20 - 1e-8 <= data["simc_execute_cost_with_warmup"] <= 40 + 1e-8
                and (control.health == 15 or casts <= rate + 1e-10),
                f"{label} external Execute and Sudden Death",
            )
        else:
            spent = data["sd_consumed_per_s"]
            require(
                0 < spent <= rate <= data["sd_tries_per_s"]
                and spent <= casts + 5.51e-9
                and (control.health == 15 or abs(spent - casts) <= 5.51e-9),
                f"{label} Sudden Death spends",
            )


SERIES = SuddenAbandon(
    "sudden-abandon",
    __file__,
    verify,
    abandon.EXTRA.union(sudden.SD),
    abandon.OBSERVED.union(
        {
            "simc_sd_per_s",
            "simc_sd_refresh_per_s",
            "simc_sd_uptime",
            "simc_execute_cost",
            "simc_execute_cost_with_warmup",
        }
    ),
    abandon.validate_extra,
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)


def show(records, cases):
    study.show(records, cases)
    for (health, profile, *_), r in cases.items():
        print(
            f"{health}% {profile} Sudden Death в минуту {60*r['sd_per_s']:.5f}/{60*r['simc_sd_per_s']:.5f}"
            f"  Execute в минуту {60*r['execute_per_s']:.5f}/{60*r['simc_execute_per_s']:.5f}"
        )


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
