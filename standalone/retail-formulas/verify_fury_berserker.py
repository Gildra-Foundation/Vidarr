"""External controls for all four ranks of Fury's tiered node 110412."""

from dataclasses import dataclass
from math import ceil, floor, fsum, isclose

from check_rotation_report import number, require
import verify_fury_abandon as abandon
import verify_fury_cooldowns as cd
import verify_fury_rotation as base

actor = abandon.actor
# M70 Live warrior tree. Three specialization entries share this node.
TALENTS = {
    1: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgBAAAAAQAIAAAAAAAAA4BA",
    2: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgBAAAAAQAIAAAAAAAAA4CA",
    3: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgBAAAAAQAIAAAAAAAAA4DA",
    4: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgBAAAAAQAIAAAAAAAAAYA",
}
MODES = tuple(("slayer", 1, 0, rank) for rank in TALENTS)


@dataclass(frozen=True)
class Control(abandon.Control):
    berserker_rank: int

    def validate(self, branch, heroes, execute):
        super().validate(branch, heroes, execute)
        require(
            (branch, self.recklessness, self.avatar, self.berserker_rank) in MODES,
            "invalid Rampaging Berserker control",
        )

    @property
    def spec_ranks(self):
        ranks = {137004: 1}
        if self.berserker_rank >= 2:
            ranks[137003] = min(self.berserker_rank - 1, 2)
        if self.berserker_rank == 4:
            ranks[137002] = 1
        return ranks

    @property
    def discount(self):
        # 1269309 #1 in tenths of rage, sc_warrior.cpp:5757–5762.
        return 15 * self.spec_ranks.get(137003, 0)

    @property
    def durations(self):
        return {"recklessness": 18 if self.berserker_rank == 4 else 12}

    @property
    def talents(self):
        return TALENTS[self.berserker_rank]

    @property
    def auras(self):
        return (*super().auras, "berserk")


def stacks(player, control, reck):
    if control.berserker_rank == 0:
        return dict(
            simc_berserk_starts_per_s=0.0,
            simc_berserk_refreshes_per_s=0.0,
            simc_berserk_granted_per_s=0.0,
            simc_berserk_mean_stacks=0.0,
            simc_berserk_uptime=0.0,
        )
    (buff,) = [b for b in player["buffs"] if b["name"] == "berserk"]
    base.check(buff, spell=1269349)
    starts = number(buff["start_count"], "starts") / cd.SECONDS
    refreshes = number(buff.get("refresh_count", 0), "refreshes") / cd.SECONDS
    # Like Executioner, stack_uptime contains one-second buckets and can
    # omit trailing zeros. Integrate the stack-seconds over the whole fight.
    series = buff["stack_uptime"]
    bins = series["data"]
    require(
        0 < len(bins) <= cd.SECONDS + 1
        and not any(bins[cd.SECONDS :])
        and all(0 <= v <= 10 + 1e-8 for v in bins)
        and isclose(series["mean"] * len(bins), fsum(bins), abs_tol=1e-8)
        and not buff.get("overflow_total")
        and not buff.get("overflow_stacks"),
        "Berserk stack timeline or overflow",
    )
    return dict(
        simc_berserk_starts_per_s=starts,
        simc_berserk_refreshes_per_s=refreshes,
        # One trigger counts once even when it supplies three stacks.
        simc_berserk_granted_per_s=starts
        + refreshes
        + 2 * reck * (control.berserker_rank == 4),
        simc_berserk_mean_stacks=fsum(bins) / cd.SECONDS,
        simc_berserk_uptime=number(buff["uptime"], "Berserk uptime") / 100,
    )


def counted(x):
    require(x >= -1e-6 and abs(x - round(x)) < 1e-6, "inconsistent aggregate count")
    return round(x)


def spending(data, control):
    """Bound measured Rampage discounts using both aggregate cost ledgers."""
    period = cd.ITERATIONS * cd.SECONDS
    n = cd.ITERATIONS + 1
    discount = control.discount

    def discounted(casts, amount):
        # Every cast costs 80, 65 or 50. Only two prices per rank.
        saving = 80 * casts - amount
        if not discount:
            require(abs(saving) <= 1e-5, "unexpected Rampage discount")
            return 0
        count = counted(saving / discount)
        require(count <= casts, "too many discounted casts")
        return count

    rampages = counted(n * data["simc_rampage_count_with_warmup"])
    paid = n * data["simc_rampage_spent_with_warmup"]
    reduced = discounted(rampages, paid)
    refunds = counted(n * data["simc_frothing_count_with_warmup"])
    # Frothing procs once at most per Rampage and refunds exactly
    # 10% of last_resource_cost, unscaled by Recklessness.
    refunded = n * data["simc_frothing_rage_with_warmup"]
    cheap_refunds = discounted(refunds, 10 * refunded)
    require(
        0 < refunds <= rampages
        and cheap_refunds <= reduced
        and refunds - cheap_refunds <= rampages - reduced,
        "Frothing Berserker counts",
    )

    # The per-action counts and costs include one warmup, unlike the
    # joint expenditure and num_executes. Let k be the integer number
    # of measured Rampages under Recklessness. Execute spends
    # X(k) = total - 80*R + discount*k, with 20–40 per cast on BOTH
    # measured and discarded samples. Rank 1 does not identify k.
    r = counted(period * data["simc_rampage_per_s"])
    e = counted(period * data["simc_execute_per_s"])
    warm_r = rampages - r
    warm_e = counted(n * data["simc_execute_count_with_warmup"]) - e
    require(
        min(warm_r, warm_e) >= 0 and (control.health == 15 or warm_e == 0),
        "invalid warmup counts",
    )
    execute = n * data["simc_rage_spent_with_warmup"] - paid
    low = max(20 * e, execute - 40 * warm_e)
    high = min(40 * e, execute - 20 * warm_e)
    base_cost = period * data["simc_spent"] - 80 * r
    first, last = 0, r
    if discount:
        first = max(0, reduced - warm_r, ceil((low - base_cost - 1e-5) / discount))
        last = min(r, reduced, floor((high - base_cost + 1e-5) / discount))
    lo = base_cost + first * discount
    hi = base_cost + last * discount
    require(
        first <= last and low - 1e-5 <= lo <= hi <= high + 1e-5,
        "inconsistent Execute and Rampage costs",
    )
    gross = (
        data["simc_rage_received_with_warmup"] + data["simc_rage_wasted_with_warmup"]
    )
    return dict(
        simc_rampage_reck_lower_per_s=first / period,
        simc_rampage_reck_upper_per_s=last / period,
        simc_execute_spend_lower=lo / period if e else 0.0,
        simc_execute_spend_upper=hi / period if e else 0.0,
        simc_generated_with_warmup=(gross - refunded / n) / cd.SECONDS,
        simc_refunded_with_warmup=refunded / n / cd.SECONDS,
    )


def reference(report, profile, branch, control):
    values = base.reference(
        report,
        profile,
        branch,
        cd.ITERATIONS,
        cd.SECONDS,
        execute=control.health == 15,
        control=control,
    )
    player = report["sim"]["players"][0]
    cd.add_clocks(values, player, control)
    values.update(stacks(player, control, values["simc_recklessness_per_s"]))
    spenders = {
        s["name"]: s["resource_gain"]["rage"]
        for s in player["stats"]
        if "rage" in s.get("resource_gain", {})
    }
    require(
        set(spenders)
        == ({"rampage", "execute"} if control.health == 15 else {"rampage"}),
        "unexpected spenders",
    )
    (refund,) = [
        g["rage"] for g in player["gains"] if g["name"] == "frothing_berserker"
    ]
    require(min(refund["actual"], refund["overflow"]) >= 0, "negative Frothing refund")
    values.update(
        simc_spent=player["collected_data"]["resource_lost"]["rage"]["mean"]
        / cd.SECONDS,
        simc_rampage_count_with_warmup=spenders["rampage"]["count"],
        simc_rampage_spent_with_warmup=spenders["rampage"]["actual"],
        simc_execute_count_with_warmup=(
            spenders["execute"]["count"] if control.health == 15 else 0.0
        ),
        simc_frothing_count_with_warmup=refund["count"],
        simc_frothing_rage_with_warmup=refund["actual"] + refund["overflow"],
    )
    values.setdefault("simc_execute_per_s", 0.0)
    values.setdefault("simc_execute_dps", 0.0)
    abandon.add_replacements(
        values, player, min_cost=80 - control.discount, control=control
    )
    values.update(spending(values, control))
    return values
