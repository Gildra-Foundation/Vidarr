"""Anger Management controls on the Slayer APL without hero talents."""

from check_rotation_report import require
import verify_fury_abandon as abandon
import verify_fury_berserker as berserker
import verify_fury_cooldowns as cd

actor = berserker.actor
# M70 Live warrior node 108543, one full rank added at bit 358.
TALENTS = {
    0: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgBAAAAAQAIAAwAAAAAAAA",
    1: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgBAAAAAQAIAAwAAAAAAAPA",
    2: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgBAAAAAQAIAAwAAAAAAAXA",
    3: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgBAAAAAQAIAAwAAAAAAAfA",
    4: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgBAAAAAQAIAAwAAAAAAAD",
}
MODES = tuple(("slayer", 1, 0, rank) for rank in TALENTS)


class Control(berserker.Control):
    class_ranks = {134032: 1}
    anger_divisor = 20  # 152278 effect 3, rage per second of cooldown

    def validate(self, branch, heroes, execute):
        abandon.Control.validate(self, branch, heroes, execute)
        require(
            (branch, self.recklessness, self.avatar, self.berserker_rank) in MODES,
            "invalid Anger Management control",
        )

    @property
    def spec_ranks(self):
        return super().spec_ranks if self.berserker_rank else {}

    @property
    def talents(self):
        return TALENTS[self.berserker_rank]

    @property
    def auras(self):
        return super().auras if self.berserker_rank else self.actions


def reduction(data, control, prefix=""):
    # sc_warrior.cpp:1448–1455,1512–1517 and util/timespan.hpp:74–76.
    # Each gross cost is divided by 20 then truncated to milliseconds.
    # All Rampage prices give integral milliseconds. A variable Execute
    # can lose less than 1 ms. The report has no per-cast reduction sum.
    upper = data[prefix + "spent"] / control.anger_divisor
    lower = upper - 0.001 * data[prefix + "execute_per_s"]
    return lower, upper


def bounds(values, control):
    low, high = reduction(values, control, "simc_")
    rate = values["simc_recklessness_per_s"]
    # The first use starts ready. In the fixed-time report, the residual
    # on the last cooldown lies between 0 and 90 s. Unlike the stationary
    # model, the cycle crossing the end need not be complete.
    offset = 1 - 90 * rate
    lower = max(0.0, offset + low)
    upper = offset + high + 90 / cd.SECONDS
    require(upper + 1e-10 >= lower, "impossible Recklessness recharge")
    return dict(
        simc_anger_reduction_lower_per_s=low,
        simc_anger_reduction_upper_per_s=high,
        simc_anger_excess_lower_per_s=lower,
        simc_anger_excess_upper_per_s=max(lower, upper),
    )


def reference(report, profile, branch, control):
    values = berserker.reference(report, profile, branch, control)
    values.update(bounds(values, control))
    return values
