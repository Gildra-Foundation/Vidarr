"""Check Strength of the Mountain and Conductivity on fixed Thane profiles.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both sets of predictions
before external verification. Use --check FOLDER for a fully offline audit.
"""

from functools import partial
from statistics import mean

from check_rotation_report import require
import measure_fury_blast as blast
import measure_fury_cooldowns as study
import verify_fury_passives as verify
import verify_fury_rotation as base

STRENGTH = "Strength of the Mountain"
CONDUCTIVITY = "Conductivity"
NAMES = {(0, 0): "база", (1, 0): STRENGTH, (0, 1): CONDUCTIVITY, (1, 1): "оба таланта"}
PAIRS = (
    ((0, 0), (1, 0), STRENGTH),
    ((0, 0), (0, 1), CONDUCTIVITY),
    ((0, 0), (1, 1), "оба таланта"),
    ((0, 1), (1, 1), STRENGTH + " при Conductivity"),
    ((1, 0), (1, 1), CONDUCTIVITY + " при Strength of the Mountain"),
)


def bolt_factor(profile, recklessness=False):
    # Both profiles are below the first DR threshold (data/ratings.json,
    # 46 rating per point). Dwarf's +2% affects the entire critical hit
    # (data/critical_damage.json). Conductivity #2 scales only its bonus.
    race, stats, _ = base.PROFILES[profile]
    rating = stats[1]
    # Recklessness #4 adds 20 percentage points during its window.
    chance = 0.05 + rating / 4600 + (0.20 if recklessness else 0)
    weighted_bonus = chance * (1.04 if race == "dwarf" else 1)
    return 1.10 * (1 + 1.10 * weighted_bonus) / (1 + weighted_bonus)


def check_predictions(frozen, *, burst=False):
    """Check all four variants before the first external measurement."""
    for key, row in frozen.items():
        health, profile, branch, strength, conductivity = key
        prior = frozen[health, profile, branch, 0, 0]
        base.check(row, thunder_blast="1", flashing_skies="1")
        multipliers = dict(
            bt_dps=1.25 if strength else 1,
            rampage_dps=1.25 if strength else 1,
            lightning_dps=bolt_factor(profile) if conductivity else 1,
        )
        if burst:
            base.check(row, snap_induction="0", recklessness="1", avatar="1")
            # 335096 is affected. Its 113344 DOT remains in the unchanged set.
            multipliers["bloodbath_dps"] = multipliers["bt_dps"]
            if conductivity:
                # The weighted factor is strictly between the two windows.
                # Crushing Blow only occurs inside Recklessness and Raging
                # Blow only outside. Both have a positive Lightning chance.
                # Their weights are damage shares, not buff uptime.
                before = float(prior["lightning_dps"])
                after = float(row["lightning_dps"])
                low = bolt_factor(profile)
                high = bolt_factor(profile, True)
                require(
                    before * low + 1.1e-6 < after < before * high - 1.1e-6,
                    f"{key} conditional Conductivity multiplier",
                )
                require(
                    row["lightning_dps"]
                    == frozen[health, profile, branch, 0, 1]["lightning_dps"],
                    f"{key} unexpected Strength bonus to Lightning",
                )
        # The fixed-state graph, frequencies, resource flows, uptimes and
        # all other damage components must be identical within a quartet.
        for field in row.keys() - set(SERIES.flags) - {"dps", "residual"}:
            if burst and conductivity and field == "lightning_dps":
                continue
            factor = multipliers.get(field, 1)
            if factor == 1:
                require(
                    row[field] == prior[field], f"{key} unexpected change in {field}"
                )
            else:
                # Bloodbath rounds to nine places, the others to six.
                rounding = 5.01e-10 if field == "bloodbath_dps" else 5.01e-7
                require(
                    abs(float(row[field]) - factor * float(prior[field]))
                    <= (1 + factor) * rounding,
                    f"{key} multiplier for {field}",
                )


class PassiveSeries(blast.BlastSeries):
    flags = ("strength_of_the_mountain", "conductivity")


SERIES = PassiveSeries(
    "passives",
    __file__,
    verify,
    extra=frozenset(blast.SERIES.flags),
    check_predictions=check_predictions,
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)


def gains(cases):
    """Within a profile and phase, report both joint and marginal gains."""
    for health in study.cd.HEALTH:
        for profile in base.PROFILES:
            for before, after, name in PAIRS:
                prior = cases[health, profile, "thane", *before]
                current = cases[health, profile, "thane", *after]
                predicted = 100 * (current["dps"] / prior["dps"] - 1)
                observed = 100 * (current["simc_dps"] / prior["simc_dps"] - 1)
                yield health, profile, name, predicted, observed


def rate_drift(cases, reference):
    """Maximum absolute shift per second versus the matching no-bonus build."""
    return max(
        (abs(row[field] - cases[*key[:3], 0, 0][field]), field, key)
        for key, row in cases.items()
        if key[3:] != (0, 0)
        for field in row
        if field.endswith("_per_s") and field.startswith("simc_") == reference
    )


def show(records, cases):
    for record in records:
        print(f"{record['file']}  {record['seconds']} с  {record['max_rss_kib']} КиБ")
    print(
        "Стационарная модель / SimC. Изменения относительно варианта без двух пассивных талантов."
    )
    for (health, profile, _, strength, conductivity), r in cases.items():
        print(
            f"{health}% {profile} {NAMES[strength,conductivity]}  DPS {r['dps']:.1f}/{r['simc_dps']:.1f} ({r['error_pct']:+.4f}%)"
            f"  BT {r['bt_dps']:.1f}/{r['simc_bloodthirst_dps']:.1f}"
            f"  Rampage {r['rampage_dps']:.1f}/{r['simc_rampage_dps']:.1f}"
            f"  молнии {r['lightning_dps']:.1f}/{r['simc_lightning_dps']:.1f}"
        )
    errors = [abs(r["error_pct"]) for r in cases.values()]
    print(f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%")
    for reference, name in ((False, "Rust"), (True, "SimC")):
        change, field, key = rate_drift(cases, reference)
        detail = f" ({field}, {key})" if change else ""
        print(
            f"{name}  Максимальное изменение частоты за 1000 с {1000 * change:.9g}{detail}"
        )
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
