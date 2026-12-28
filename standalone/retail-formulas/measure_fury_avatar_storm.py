"""Measure manual Avatar and Avatar of the Storm on two Thane profiles.

Both builds omit Improved Raging Blow and Wrath and Fury. Generate fresh
--avatar-storm forecasts for this reduced talent list in both health phases.
Use BINARY NEW_FOLDER [--simc PATH] to freeze both sets of predictions
before external verification. Use --check FOLDER for a fully offline audit.
"""

from functools import partial
from statistics import mean

from check_rotation_report import require
import measure_fury_blast as blast
import measure_fury_cooldowns as study
import verify_fury_avatar_storm as verify
import verify_fury_rotation as base


def check_predictions(frozen):
    for key, row in frozen.items():
        _, profile, _, _, storm = key
        base.check(
            row,
            storm_surge="0",
            thunder_blast="1",
            flashing_skies="1",
            recklessness="0",
            avatar="1",
        )
        # Avatar of the Storm resets the shared cooldown on each manual
        # activation only.
        haste = 1 + base.PROFILES[profile][1][2] / 4400
        casts = float(row["tc_per_s"]) + float(row["blast_per_s"])
        resets = storm * float(row["avatar_per_s"])
        require((casts - resets) * 6 / haste <= 1 + 3e-8, f"{key} shared cooldown")


def check_clocks(data, control, label):
    manual = data["avatar_per_s"]
    procs = data["avatar_procs_per_s"]
    uptime = data["avatar_uptime"]
    require(
        data["recklessness_per_s"]
        == data["recklessness_uptime"]
        == data["overlap"]
        == 0
        and 0 < manual <= 1 / 90 + 5.1e-10
        and 0 < uptime <= 1
        and abs(uptime - 20 * manual - 4 * procs) <= 1.051e-8
        and data["thunder_wait_rounding"] == data["avatar_extensions_per_s"] == 0,
        f"{label} Avatar uptime or cooldown",
    )
    # Each parent has one random check at p or 1.3p. Each Blast also
    # has a guaranteed bolt. Recover the frequency of parents OUTSIDE
    # Avatar from each weighted total. Both simultaneous bolts see the
    # same pre-cast aura. The conditional frequencies need not equal
    # the fraction of time outside Avatar.
    p = 0.25 * 1.30
    high = 1.30 * p
    blasts = data["blast_per_s"]
    parents = data["tc_per_s"] + data["rb_per_s"] + data["execute_per_s"] + blasts
    outside = (high * parents + blasts - data["lightning_per_s"]) / (high - p)
    outside_blasts = ((high + 1) * blasts - data["blast_lightning_per_s"]) / (high - p)
    expected = 0.10 * (p * outside + outside_blasts)
    # Parent frequencies round to 8, Blast to 9 and procs to 12 places.
    require(
        (procs > 0) == bool(control.avatar_of_the_storm)
        and abs(procs - control.avatar_of_the_storm * expected) <= 5.31e-9,
        f"{label} conditional Avatar procs",
    )


class AvatarSeries(blast.BlastSeries):
    flags = ("capacitance", "avatar_of_the_storm")

    def check(self, data, branch, control, label, reference=False):
        super().check(data, branch, control, label, reference)
        if reference:
            paired = 2 * control.avatar_of_the_storm * data["simc_avatar_per_s"]
            require(
                abs(data["simc_blast_from_avatar_per_s"] - paired) <= 1e-10,
                f"{label} manual Avatar charges",
            )
            verify.check_duration(data, control)
        else:
            check_clocks(data, control, label)


SERIES = AvatarSeries(
    "avatar-storm",
    __file__,
    verify,
    extra=frozenset(
        study.EXTRA
        | {
            "thunder_blast",
            "flashing_skies",
            "storm_surge",
            "thunder_wait_rounding",
            "avatar_extensions_per_s",
            "avatar_procs_per_s",
        }
    ),
    metrics=frozenset(verify.METRICS),
    check_predictions=check_predictions,
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)


def gains(cases):
    for health in study.cd.HEALTH:
        for profile in base.PROFILES:
            for branch, cap, storm in verify.MODES:
                if not storm:
                    continue
                prior = cases[health, profile, branch, cap, 0]
                current = cases[health, profile, branch, cap, 1]
                predicted = 100 * (current["dps"] / prior["dps"] - 1)
                observed = 100 * (current["simc_dps"] / prior["simc_dps"] - 1)
                yield health, profile, cap, predicted, observed


def show(records, cases):
    for record in records:
        print(f"{record['file']}  {record['seconds']} с  {record['max_rss_kib']} КиБ")
    print("Стационарная модель / SimC. Частоты в минуту.")
    for (health, profile, _, cap, storm), r in cases.items():
        print(
            f"{health}% {profile} Capacitance+Surge={cap} Avatar of the Storm={storm}"
            f"  DPS {r['dps']:.1f}/{r['simc_dps']:.1f} ({r['error_pct']:+.4f}%)"
            f"  время Avatar {r['avatar_uptime']:.4%}/{r['simc_avatar_uptime']:.4%}"
            f"  вручную {60*r['avatar_per_s']:.5f}/{60*r['simc_avatar_per_s']:.5f}"
            f"  от молний {60*r['avatar_procs_per_s']:.5f}/{60*r['simc_avatar_procs_per_s']:.5f}"
            f"  выдача Blast {60*r['blast_granted_per_s']:.5f}/{60*r['simc_blast_granted_per_s']:.5f}"
            f"  потери {60*r['blast_wasted_per_s']:.5f}/{60*r['simc_blast_wasted_per_s']:.5f}"
        )
    errors = [abs(r["error_pct"]) for r in cases.values()]
    print(f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%")
    differences = []
    for health, profile, cap, prediction, reference in gains(cases):
        differences.append(abs(prediction - reference))
        print(
            f"{health}% {profile} Capacitance+Surge={cap} + Avatar of the Storm  {prediction:+.4f}% / {reference:+.4f}%"
            f"  {prediction-reference:+.4f} п.п."
        )
    print(
        f"Средняя абсолютная ошибка прироста {mean(differences):.5f} п.п.,"
        f" максимум {max(differences):.5f} п.п."
    )


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
