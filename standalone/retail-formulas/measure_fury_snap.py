"""Measure Snap Induction and Flashing Skies with both cooldowns and Reckless Abandon.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both sets of predictions
before external verification. Use --check FOLDER for a fully offline audit.
"""

from functools import partial
from statistics import mean

from check_rotation_report import require
import measure_fury_abandon as abandon
import measure_fury_blast as blast
import measure_fury_cooldowns as study
import verify_fury_rotation as base
import verify_fury_snap as verify


class SnapSeries(blast.BlastSeries):
    flags = ("snap_induction", "flashing_skies")

    def check(self, data, branch, control, label, reference=False):
        if reference:
            for field, expected in verify.sources(data, control).items():
                require(abs(data[field] - expected) <= 1e-10, f"{label} {field}")
        else:
            require(
                data["recklessness"] == data["avatar"] == data["thunder_blast"] == 1,
                f"{label} mandatory abilities",
            )
        study.validate_clocks(data, control, label, reference)
        super().check(data, branch, control, label, reference)


SERIES = SnapSeries(
    "snap",
    __file__,
    verify,
    frozenset(study.EXTRA | abandon.EXTRA | {"thunder_blast"}),
    frozenset(
        study.METRICS
        | abandon.OBSERVED
        | verify.SOURCES
        | {f"simc_{base.CRUSHING_LIGHTNING}_{unit}" for unit in ("dps", "per_s")}
    ),
    abandon.validate_extra,
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)

NAMES = {(0, 0): "база", (1, 0): "Snap Induction", (0, 1): "Flashing Skies"}
PAIRS = (
    ((0, 0), (1, 0), "Snap Induction"),
    ((0, 0), (0, 1), "Flashing Skies"),
    ((1, 0), (0, 1), "Flashing Skies относительно Snap Induction"),
)


def gains(cases):
    """Match the two additions and the choice swap within each profile and phase."""
    for health in verify.cd.HEALTH:
        for profile in base.PROFILES:
            for before, after, name in PAIRS:
                prior = cases[health, profile, "thane", *before]
                current = cases[health, profile, "thane", *after]
                predicted = 100 * (current["dps"] / prior["dps"] - 1)
                observed = 100 * (current["simc_dps"] / prior["simc_dps"] - 1)
                yield health, profile, name, predicted, observed


def show(records, cases):
    for record in records:
        print(f"{record['file']}  {record['seconds']} с  {record['max_rss_kib']} КиБ")
    print(
        "Стационарная модель / SimC. Частоты в секунду. BT и Bloodbath делят счётчик выдачи."
    )
    for (health, profile, _, snap, flash), r in cases.items():
        granted = snap * r["recklessness_per_s"]
        forced = flash * r["blast_per_s"]
        print(
            f"{health}% {profile} {NAMES[snap,flash]}  DPS {r['dps']:.1f}/{r['simc_dps']:.1f} ({r['error_pct']:+.4f}%)"
            f"  расход ярости {r['spent']:.4f}/{r['simc_spent']:.4f}"
            f"  тики Bloodbath {r['bloodbath_ticks_per_s']:.5f}/{r['simc_bloodbath_ticks_per_s']:.5f}"
            f"  DPS кровотечения {r['bloodbath_dot_dps']:.2f}/{r['simc_bloodbath_dot_dps']:.2f}"
        )
        print(
            f"  заряды Snap {granted:.5f}/{r['simc_blast_from_snap_per_s']:.5f}"
            f"  от BT и Bloodbath {r['blast_granted_per_s']-granted:.5f}/{r['simc_blast_from_bloodthirst_and_bloodbath_per_s']:.5f}"
            f"  расход {r['blast_per_s']:.5f}/{r['simc_thunder_blast_per_s']:.5f}"
            f"  переполнение {r['blast_wasted_per_s']:.5f}/{r['simc_blast_wasted_per_s']:.5f}"
            f"  истечение {r['blast_expired_per_s']:.5f}/[{r['simc_blast_expired_lower_per_s']:.5f}, "
            f"{r['simc_blast_expired_upper_per_s']:.5f}]"
        )
        print(
            f"  все молнии {r['lightning_per_s']:.5f}/{r['simc_lightning_per_s']:.5f}"
            f"  случайные от Blast {r['blast_lightning_per_s']-forced:.5f}/{r['simc_blast_random_lightning_per_s']:.5f}"
            f"  гарантированные {forced:.5f}/{r['simc_blast_forced_lightning_per_s']:.5f}"
        )
    errors = [abs(r["error_pct"]) for r in cases.values()]
    print(f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%")
    differences = {name: [] for _, _, name in PAIRS}
    for health, profile, name, prediction, reference in gains(cases):
        differences[name].append(abs(prediction - reference))
        print(
            f"{health}% {profile}  {name}  {prediction:+.4f}% / {reference:+.4f}%"
            f"  {prediction - reference:+.4f} п.п."
        )
    for name, errors in differences.items():
        print(
            f"{name}  Средняя абсолютная ошибка прироста {mean(errors):.5f} п.п., максимум {max(errors):.5f} п.п."
        )


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
