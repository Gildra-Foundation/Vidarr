"""Measure four ranks of Rampaging Berserker over the frozen Abandon baseline.

Use BINARY NEW_FOLDER [--simc PATH] or --check FOLDER for offline audit.
Per-action costs include one warmup, so the reference exposes inclusive
bounds for Execute spend and Rampages inside Recklessness. At rank 1
the latter are unidentifiable (no discount). Generation and refunds
are gross rage per second with warmup. Total spend excludes warmup.
"""

from functools import partial
from math import isclose
from statistics import mean

from check_rotation_report import DEFAULT, require
import measure_fury_abandon as abandon
import measure_fury_cooldowns as study
import verify_fury_abandon as ordinary
import verify_fury_berserker as verify

STACKS = {"berserk_mean_stacks", "berserk_uptime", "berserk_granted_per_s"}
OBSERVED = {
    "simc_" + key
    for key in STACKS
    | {
        "berserk_starts_per_s",
        "berserk_refreshes_per_s",
        "rampage_count_with_warmup",
        "rampage_spent_with_warmup",
        "execute_count_with_warmup",
        "frothing_count_with_warmup",
        "frothing_rage_with_warmup",
        "generated_with_warmup",
        "refunded_with_warmup",
        "rampage_reck_lower_per_s",
        "rampage_reck_upper_per_s",
        "execute_spend_lower",
        "execute_spend_upper",
    }
}


def check_stacks(data, control, label, reference):
    prefix = "simc_" if reference else ""
    if control.berserker_rank == 0:
        require(
            all(v == 0 for k, v in data.items() if k.startswith(prefix + "berserk_")),
            f"{label} unexpected Berserk",
        )
        return
    grants = data[prefix + "berserk_granted_per_s"]
    stacks = data[prefix + "berserk_mean_stacks"]
    uptime = data[prefix + "berserk_uptime"]
    casts = data[prefix + "rampage_per_s"]
    triple = data[prefix + "recklessness_per_s"] if control.berserker_rank == 4 else 0
    # sc_warrior.cpp:5794,7173,8486 and buff.cpp:822. A hard cast at
    # rank 4 supplies three stacks and can block one Rampage grant via
    # the shared 500 ms ICD. At most one delayed (+1 ms) grant clips.
    end = 1 / study.cd.SECONDS if reference else 0
    require(
        casts + 3 * triple - min(casts, triple) - end - 1e-8
        <= grants
        <= casts + 3 * triple + 1e-8
        and 0 < uptime <= 1
        and uptime - 1e-8 <= stacks <= 10 * uptime + 1e-8
        and -1e-8 <= 8 * grants - stacks <= 80 * end + 1e-8,
        f"{label} Berserk stacks, grants or uptime",
    )
    if reference:
        starts = data["simc_berserk_starts_per_s"]
        refreshes = data["simc_berserk_refreshes_per_s"]
        require(
            starts > 0
            and isclose(grants, starts + refreshes + 2 * triple)
            and 8 * (starts - end) - 1e-8 <= uptime <= 8 * (starts + refreshes) + 1e-8,
            f"{label} Berserk triggers",
        )


def check_resources(data, control, label, reference):
    check_stacks(data, control, label, reference)
    if reference:
        require(data["simc_enrage_fraction"] <= 1, f"{label} Enrage")
        for key, expected in verify.spending(data, control).items():
            require(abs(data[key] - expected) <= 1e-10, f"{label} {key}")
        return
    require(
        data["residual"] <= 1e-10 and max(data["idle"], data["enrage"]) <= 1,
        f"{label} state bounds",
    )
    casts, inside = data["rampage_per_s"], data["rampage_reck_per_s"]
    spent, cost = data["spent"], data["execute_spend"]
    count = data["execute_per_s"]
    # Frothing Berserker returns 10% of the actual price with probability
    # 20%. Neither the discount nor the refund applies to Execute.
    require(
        inside <= casts + 5.51e-9
        and 20 * count - 1.06e-7 <= cost <= 40 * count + 2.06e-7
        and abs(spent - cost - 80 * casts + control.discount * inside) <= 4.26e-7
        and abs(data["refunded"] - 0.02 * (spent - cost)) <= 5.3e-9
        and abs(data["generated"] + data["refunded"] - spent - data["wasted"])
        <= 2.01e-8,
        f"{label} discounted Rampage, Execute or rage balance",
    )


class BerserkerSeries(study.Series):
    flags = (*study.Series.flags, "berserker_rank")
    choices = {"berserker_rank": tuple(map(str, verify.TALENTS))}
    resource_check = staticmethod(check_resources)

    def observed_fields(self):
        return super().observed_fields() - {"simc_execute_spend"}


SERIES = BerserkerSeries(
    "berserker",
    __file__,
    verify,
    abandon.EXTRA.union(STACKS, {"berserker_rank", "rampage_reck_per_s"}),
    abandon.OBSERVED.union(OBSERVED),
    abandon.validate_extra,
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)


def gains(cases):
    """Match fixed profiles and health phases against the archived rank 0."""
    _, baseline = abandon.audit(DEFAULT / "abandon")
    for key, row in cases.items():
        health, profile, branch, reck, avatar, rank = key
        before = baseline[key[:-1]]
        ctl = verify.Control(health, reck, avatar, rank)
        actor = verify.actor(profile, branch, ctl)
        suffix = "".join(f"/{entry}:{value}" for entry, value in ctl.spec_ranks.items())
        original = ordinary.actor(
            profile, branch, ordinary.Control(health, reck, avatar)
        )
        require(
            actor.count(suffix) == 1 and actor.replace(suffix, "") == original,
            "baseline actor mismatch",
        )
        expected = 100 * (row["dps"] / before["dps"] - 1)
        actual = 100 * (row["simc_dps"] / before["simc_dps"] - 1)
        yield health, profile, rank, expected, actual


def show(records, cases):
    for record in records:
        print(f"{record['file']}  {record['seconds']} с  {record['max_rss_kib']} КиБ")
    print(
        "Стационарная модель / SimC. Прирост относительно Reckless Abandon без Rampaging Berserker."
    )
    errors, changes = [], []
    for h, p, k, expected, actual in gains(cases):
        row = cases[h, p, "slayer", 1, 0, k]
        errors.append(abs(row["error_pct"]))
        changes.append(abs(expected - actual))
        print(
            f"{h}% {p} ранг {k}  DPS {row['dps']:.1f}/{row['simc_dps']:.1f} ({row['error_pct']:+.4f}%)"
            f"  стаки {row['berserk_mean_stacks']:.5f}/{row['simc_berserk_mean_stacks']:.5f}"
            f"  прирост {expected:+.4f}%/{actual:+.4f}% ({expected-actual:+.4f} п.п.)"
        )
    print(
        f"Средняя абсолютная ошибка DPS {mean(errors):.5f}%, максимум {max(errors):.5f}%"
    )
    print(
        f"Средняя абсолютная ошибка прироста {mean(changes):.5f} п.п., максимум {max(changes):.5f} п.п."
    )


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
