"""Measure two-second Avatar extensions on both Thane choice-node variants.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both sets of predictions
before external verification. Use --check FOLDER for a fully offline audit.
"""

from functools import partial
from statistics import mean

from check_rotation_report import require
import measure_fury_blast as blast
import measure_fury_cooldowns as study
import measure_fury_surge as surge
import verify_fury_capacitance as verify
import verify_fury_rotation as base
import verify_fury_snap as snap


def check_predictions(frozen):
    for (health, profile, branch, choice, _), row in frozen.items():
        base.check(
            row, storm_surge="1", recklessness="1", avatar="1", thunder_blast="1"
        )
        if int(row["capacitance"]):
            # One random roll per parent, p=25% with Gathering Clouds
            # (+30%). Avatar adds another 30% to that chance. A guaranteed
            # Flashing Skies bolt is separate. Recover the coupled rate
            # of Blasts under Avatar independently of the uptime identity.
            casts = float(row["blast_per_s"])
            extra = float(row["avatar_extensions_per_s"])
            chance = 0.25 * 1.30
            bolts = (chance + 1 - choice) * casts + chance * 0.30 * extra
            require(
                abs(float(row["blast_lightning_per_s"]) - bolts) <= 1.17e-9,
                f"{health} {profile} Blast lightning and Avatar extensions",
            )
        # Use each row's actual extended uptime for the recharge budget.
        surge.check_predictions({(health, profile, branch, choice, 1): row})


def check_clocks(data, control, label, reference):
    prefix = "simc_" if reference else ""
    starts = data[prefix + "avatar_per_s"]
    reck = data[prefix + "recklessness_per_s"]
    uptime = data[prefix + "avatar_uptime"]
    window = data[prefix + "recklessness_uptime"]
    # Both manual abilities lead the APL. They start together, with no
    # extra source of Recklessness, reduction or additional Avatar casts.
    require(
        0 < starts <= 1 / 90 + 5.1e-10
        and 0 < reck <= 1 / 90 + 5.1e-10
        and abs(starts - reck) <= 1e-9
        and 0 < window <= uptime <= 1,
        f"{label} paired cooldowns",
    )
    missing = 12 * reck - window
    cap = 12 / study.cd.SECONDS if reference else 0
    require(-6.51e-9 <= missing <= cap + 6.51e-9, f"{label} Recklessness duration")
    if reference:
        lo, hi = data["simc_overlap_lower"], data["simc_overlap_upper"]
        require(
            max(0, window + uptime - 1) - 1e-8 <= lo <= hi + 1e-12
            and hi > 0
            and abs(hi - window) <= 1e-8,
            f"{label} measured overlap",
        )
        for field, expected in verify.extension_bounds(data, control).items():
            require(abs(data[field] - expected) <= 1e-10, f"{label} {field}")
    else:
        require(abs(data["overlap"] - window) <= 1e-9, f"{label} cooldown overlap")
        extensions = data["avatar_extensions_per_s"]
        # Starts and uptime round to nine places, extensions to twelve.
        require(
            0 <= extensions <= data["blast_per_s"] + 5.01e-10
            and (control.capacitance or extensions == 0)
            and abs(uptime - 20 * starts - 2 * extensions) <= 1.051e-8,
            f"{label} Avatar extensions or uptime",
        )


class CapacitanceSeries(blast.BlastSeries):
    flags = ("snap_induction", "capacitance")

    def check(self, data, branch, control, label, reference=False):
        super().check(data, branch, control, label, reference)
        check_clocks(data, control, label, reference)
        if reference:
            for field, expected in snap.sources(data, control).items():
                require(abs(data[field] - expected) <= 1e-10, f"{label} {field}")
        else:
            require(
                data["thunder_wait_rounding"] <= data["idle"] + 1e-8,
                f"{label} Thunder wait rounding",
            )


SERIES = CapacitanceSeries(
    "capacitance",
    __file__,
    verify,
    extra=surge.SERIES.extra.union({"storm_surge", "avatar_extensions_per_s"}),
    metrics=surge.SERIES.metrics.union(verify.METRICS),
    additional_damage=surge.SERIES.additional_damage,
    check_predictions=check_predictions,
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)
pairs = surge.pairs
gains = surge.gains
thunder = surge.thunder


def show(records, cases):
    for record in records:
        print(f"{record['file']}  {record['seconds']} с  {record['max_rss_kib']} КиБ")
    print(
        "Стационарная модель / SimC. Границы продлений учитывают возможное обрезание последнего Avatar."
    )
    for (health, profile, _, choice, cap), r in cases.items():
        rate, direct = thunder(r)
        observed, amount = thunder(r, True)
        print(
            f"{health}% {profile} {surge.CHOICES[choice]}{' + Capacitance' if cap else ''}"
            f"  DPS {r['dps']:.1f}/{r['simc_dps']:.1f} ({r['error_pct']:+.4f}%)"
            f"  время Avatar {r['avatar_uptime']:.4%}/{r['simc_avatar_uptime']:.4%}"
            f"  продлений/мин {60*r['avatar_extensions_per_s']:.5f}/[{60*r['simc_avatar_extensions_lower_per_s']:.5f}, "
            f"{60*r['simc_avatar_extensions_upper_per_s']:.5f}]"
            f"  Clap и Blast в минуту {rate*60:.4f}/{observed*60:.4f}"
            f"  прямой DPS {direct:.2f}/{amount:.2f}"
            f"  отсрочка Rust при округлении {1000*r['thunder_wait_rounding']:.6f} с на 1000 с"
        )
    errors = [abs(r["error_pct"]) for r in cases.values()]
    print(f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%")
    differences = []
    for health, profile, name, prediction, reference in gains(cases):
        differences.append(abs(prediction - reference))
        print(
            f"{health}% {profile} {name} + Capacitance  {prediction:+.4f}% / {reference:+.4f}%"
            f"  {prediction-reference:+.4f} п.п."
        )
    print(
        f"Средняя абсолютная ошибка прироста {mean(differences):.5f} п.п.,"
        f" максимум {max(differences):.5f} п.п."
    )


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
