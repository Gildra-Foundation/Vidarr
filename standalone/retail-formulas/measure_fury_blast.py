"""Measure Thunder Blast and Flashing Skies, or audit a previously saved study.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both sets of predictions
before external verification. Use --check FOLDER for a fully offline audit.
"""

from functools import partial
from math import fsum, isclose
from statistics import mean

from check_rotation_report import check_rage, require, schema, COMPONENTS
import measure_fury_cooldowns as study
import verify_fury_blast as verify
import verify_fury_rotation as base

BLAST = {
    "blast_" + field
    for field in (
        "per_s",
        "dps",
        "uptime",
        "granted_per_s",
        "wasted_per_s",
        "expired_per_s",
        "lightning_per_s",
    )
}
DIRECT = (*base.HANDS, *base.ATTACKS, "thunder_clap", "thunder_blast", "execute")
OBSERVED = (
    {
        f"simc_{name}_{unit}"
        for name in (*DIRECT, *verify.BOLTS, "lightning")
        for unit in ("dps", "per_s")
    }
    | {
        "simc_blast_" + field
        for field in (
            "uptime",
            "starts_per_s",
            "refreshes_per_s",
            "granted_per_s",
            "wasted_per_s",
            "expire_events_per_s",
            "expired_lower_per_s",
            "expired_upper_per_s",
        )
    }
    | {
        "simc_dps",
        "simc_se",
        "simc_enrage_fraction",
        "simc_spent",
        "simc_execute_spend",
        "simc_thunder_clap_rage_per_cast_with_warmup",
        "simc_thunder_blast_rage_per_cast_with_warmup",
    }
)


def validate_prediction(data, control, label):
    require(
        data["residual"] <= 1e-10 and max(data["idle"], data["enrage"]) <= 1,
        f"{label} state bounds",
    )
    check_rage(data, label)
    if control.thunder_blast:
        casts = data["blast_per_s"]
        grants = data["blast_granted_per_s"]
        # One independent 35% check per BT or Bloodbath. Snap always
        # adds one stack on Recklessness, including attempts at the cap.
        expected = 0.35 * (data["bt_per_s"] + data.get("bloodbath_per_s", 0))
        if data.get("snap_induction"):
            expected += data["recklessness_per_s"]
        tolerance = 2.94e-9 if "bloodbath_per_s" in data else 2.26e-9
        if data.get("avatar_of_the_storm"):
            expected += 2 * data["avatar_per_s"]
            tolerance += 1e-9
        require(
            abs(grants - expected) <= tolerance
            and abs(
                grants
                - casts
                - data["blast_wasted_per_s"]
                - data["blast_expired_per_s"]
            )
            <= 2.01e-9,
            f"{label} stack balance",
        )
    else:
        require(all(data[field] == 0 for field in BLAST), f"{label} unexpected Blast")
    # Without Avatar the bolt rate is exact. With Avatar its value
    # depends on the joint law of casts and buff state, not just uptime.
    low = 0.325
    high = 0.4225 if "avatar" in control.actions else low
    casts = data["blast_per_s"]
    random = data["blast_lightning_per_s"] - casts * control.flashing_skies
    require(
        low * casts - 1.22e-9 <= random <= high * casts + 1.22e-9,
        f"{label} Flashing Skies frequency",
    )
    other = (
        data["rb_per_s"]
        + data["tc_per_s"]
        + data["execute_per_s"]
        + data.get("crushing_blow_per_s", 0)
    )
    regular = data["lightning_per_s"] - data["blast_lightning_per_s"]
    require(
        low * other - 1.06e-8 <= regular <= high * other + 1.21e-8,
        f"{label} combined lightning frequency",
    )


def validate_reference(data, control, label):
    cost = data["simc_execute_spend"]
    casts = data["simc_execute_per_s"]
    # Gross gain per cast is averaged over the Recklessness window
    # and its complement. It includes the discarded warmup encounter.
    factor = 1.5 if "recklessness" in control.actions else 1.0
    clap = data["simc_thunder_clap_rage_per_cast_with_warmup"]
    blast = data["simc_thunder_blast_rage_per_cast_with_warmup"]
    require(
        data["simc_enrage_fraction"] <= 1
        and 20 * casts - 1e-8 <= cost <= 40 * casts + 1e-8
        and isclose(data["simc_spent"], 80 * data["simc_rampage_per_s"] + cost)
        and 8 - 1e-10 <= clap <= 8 * factor + 1e-10
        and 10 * control.thunder_blast - 1e-10
        <= blast
        <= 10 * control.thunder_blast * factor + 1e-10,
        f"{label} reference rage or Enrage",
    )
    grants = data["simc_blast_granted_per_s"]
    refreshes = data["simc_blast_refreshes_per_s"]
    paired = data.get("simc_blast_from_avatar_per_s", 0)
    waste = data["simc_blast_wasted_per_s"]
    overflows = data.get("simc_blast_overflow_events_per_s", waste)
    opportunities = (
        data["simc_bloodthirst_per_s"]
        + data.get("simc_bloodbath_per_s", 0)
        + data.get("simc_blast_from_snap_per_s", 0)
        + paired
    )
    require(
        isclose(grants, data["simc_blast_starts_per_s"] + refreshes + paired / 2)
        and paired <= grants + 1e-10
        and grants <= control.thunder_blast * opportunities + 1e-10
        and overflows <= refreshes + 1e-10
        and overflows <= waste + 1e-10
        and waste <= overflows + min(overflows, paired / 2) + 1e-10,
        f"{label} reference stack grants",
    )
    for k, expected in verify.expiry_bounds(data).items():
        require(abs(data[k] - expected) <= 1e-10, f"{label} {k}")
    # Only the extra Flashing Skies strike is guaranteed. Do not compare
    # individual random outcomes with the exact stationary proc probability.
    for bolt in control.bolts:
        action = bolt.removeprefix("lightning_strike_")
        parent = data[f"simc_{action}_per_s"]
        rate = data[f"simc_{bolt}_per_s"]
        forced = control.flashing_skies if bolt == verify.BOLT else 0
        require(
            forced * parent - 1e-10 <= rate <= (1 + forced) * parent + 1e-10
            and (rate > 0) == (parent > 0) == (data[f"simc_{bolt}_dps"] > 0),
            f"{label} {bolt} events",
        )
    for unit in ("dps", "per_s"):
        total = fsum(data[f"simc_{bolt}_{unit}"] for bolt in control.bolts)
        require(
            isclose(total, data["simc_lightning_" + unit]), f"{label} lightning {unit}"
        )


class BlastSeries(study.Series):
    flags = ("thunder_blast", "flashing_skies")
    heroes = True

    def prediction_fields(self, health):
        # The Thane-only output has no Slayer Executioner state.
        return (
            schema(False, False, study.SOURCES if health == 15 else COMPONENTS)
            | set(self.flags)
            | BLAST
            | self.extra
        )

    def observed_fields(self):
        return OBSERVED | self.metrics

    def check(self, data, branch, control, label, reference=False):
        prefix = "simc_" if reference else ""
        require(
            all(v >= 0 for v in data.values()) and data[prefix + "dps"] > 0,
            f"{label} negative metric or zero DPS",
        )
        uptime = data[prefix + "blast_uptime"]
        require(
            (uptime > 0) == bool(control.thunder_blast) and uptime <= 1,
            f"{label} Blast uptime",
        )
        names = (*DIRECT, "lightning") if reference else (*study.SOURCES, "blast")
        for name in names:
            active = (
                name not in ("ww", "whirlwind", "slayer")
                and (name != "execute" or control.health == 15)
                and (name not in ("blast", "thunder_blast") or control.thunder_blast)
            )
            require(
                (data[f"{prefix}{name}_dps"] > 0) == active, f"{label} {name} damage"
            )
            if name != "auto":
                require(
                    (data[f"{prefix}{name}_per_s"] > 0) == active,
                    f"{label} {name} frequency",
                )
        total = fsum(data[f"{prefix}{name}_dps"] for name in names)
        if self.additional_damage:
            total += self.additional_damage(data, control, label, reference)
        require(
            abs(total - data[prefix + "dps"]) <= (1e-7 if reference else 5.01e-6),
            f"{label} total damage",
        )
        if reference:
            validate_reference(data, control, label)
        else:
            validate_prediction(data, control, label)


SERIES = BlastSeries("blast", __file__, verify)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)


def gains(cases):
    """Match adjacent talent choices within the same health and stat control."""
    for health in verify.HEALTH:
        for profile in base.PROFILES:
            prior = cases[health, profile, "thane", 0, 0]
            for flash, name in enumerate(("Thunder Blast", "Flashing Skies")):
                current = cases[health, profile, "thane", 1, flash]
                prediction = 100 * (current["dps"] / prior["dps"] - 1)
                reference = 100 * (current["simc_dps"] / prior["simc_dps"] - 1)
                yield health, profile, name, prediction, reference
                prior = current


def show(records, cases):
    for record in records:
        print(f"{record['file']}  {record['seconds']} с  {record['max_rss_kib']} КиБ")
    print(
        "Стационарная модель / SimC. Частоты в секунду. Истечение в SimC ограничено по числу событий и остатку стаков."
    )
    for (health, profile, _, active, flash), r in cases.items():
        name = "Thane" + " + Thunder Blast" * active + " + Flashing Skies" * flash
        print(
            f"{health}% {profile} {name}  DPS {r['dps']:.1f}/{r['simc_dps']:.1f} ({r['error_pct']:+.4f}%)"
            f"  молнии {r['lightning_per_s']:.5f}/{r['simc_lightning_per_s']:.5f}"
            f"  расход ярости {r['spent']:.4f}/{r['simc_spent']:.4f}"
        )
        if active:
            print(
                f"  Blast DPS {r['blast_dps']:.1f}/{r['simc_thunder_blast_dps']:.1f}"
                f"  молнии Blast {r['blast_lightning_per_s']:.5f}/{r['simc_lightning_strike_thunder_blast_per_s']:.5f}"
                f"  время {r['blast_uptime']:.3%}/{r['simc_blast_uptime']:.3%}"
            )
            print(
                f"  выдача {r['blast_granted_per_s']:.5f}/{r['simc_blast_granted_per_s']:.5f}"
                f"  расход {r['blast_per_s']:.5f}/{r['simc_thunder_blast_per_s']:.5f}"
                f"  переполнение {r['blast_wasted_per_s']:.5f}/{r['simc_blast_wasted_per_s']:.5f}"
                f"  истечение {r['blast_expired_per_s']:.5f}/[{r['simc_blast_expired_lower_per_s']:.5f}, "
                f"{r['simc_blast_expired_upper_per_s']:.5f}]"
            )
    errors = [abs(r["error_pct"]) for r in cases.values()]
    print(f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%")

    differences = []
    for health, profile, name, prediction, reference in gains(cases):
        differences.append(abs(prediction - reference))
        print(
            f"{health}% {profile} + {name}  {prediction:+.4f}% / {reference:+.4f}%"
            f"  {prediction - reference:+.4f} п.п."
        )
    print(
        f"Средняя абсолютная ошибка прироста {mean(differences):.5f} п.п.,"
        f" максимум {max(differences):.5f} п.п."
    )


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
