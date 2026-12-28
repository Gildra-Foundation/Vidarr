"""Read-only external controls for the Fury cooldown measurement.

No hero talents or Sudden Death. The two APL names identify priority lists.
All data returned here is for comparison with already frozen predictions.
"""

from dataclasses import dataclass
from math import fsum, isclose

from check_rotation_report import number, require
import verify_fury_rotation as base
from verify_fury_sudden import cross_check_costs

HEALTH = (100, 15)
ITERATIONS = 300
SECONDS = 14 * 90
# Entry, spell (action and aura), full duration in seconds.
BUTTONS = {"recklessness": (112281, 1719, 12), "avatar": (112285, 107574, 20)}
# generate_traits_hash in M70, Live 12.1.0.69587. Starting from base.TALENTS,
# full node 90412 is 1100, choice 0 on node 90415 is 110100 (least bit first).
TALENTS = {
    (1, 0): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGDMAAAAAACABAAAAAAAAAA",
    (0, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGWwAAAAAAIAEAAAAAAAAAA",
    (1, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGzCGAAAAAABgAAAAAAAAAAA",
}
MODES = (("slayer", 1, 0), *(("thane", *flags) for flags in TALENTS))


@dataclass(frozen=True)
class Control:
    health: int
    recklessness: int
    avatar: int
    slayer_entries = ()
    attacks = ()
    damage_sources = ()

    def validate(self, branch, heroes, execute):
        require(
            self.health in HEALTH
            and not heroes
            and execute == (self.health == 15)
            and (branch, self.recklessness, self.avatar) in MODES,
            "invalid cooldown control",
        )

    @property
    def actions(self):
        return tuple(name for name in BUTTONS if getattr(self, name))

    @property
    def auras(self):
        return self.actions

    @property
    def spec_entries(self):
        return tuple(BUTTONS[name][0] for name in self.actions)

    @property
    def talents(self):
        return TALENTS[self.recklessness, self.avatar]


def actor(profile, branch, control):
    return base.actor(profile, branch, execute=control.health == 15, control=control)


def intervals(buff, fraction):
    # buff_t::update_stack_uptime_array accumulates each second separately.
    # These are single-stack auras. SimC can omit trailing empty seconds or
    # retain the empty bucket at the exact end of a fixed-length encounter.
    data = buff["stack_uptime"]["data"]
    require(
        len(data) <= SECONDS + 1
        and not any(data[SECONDS:])
        and all(0 <= v <= 1 + 1e-10 for v in data)
        and isclose(fsum(data) / SECONDS, fraction, abs_tol=1e-8),
        "invalid cooldown timeline",
    )
    return [min(1.0, x) for x in data[:SECONDS]] + [0.0] * (SECONDS - len(data))


def reference(report, profile, branch, control):
    execute = control.health == 15
    values = base.reference(
        report, profile, branch, ITERATIONS, SECONDS, execute=execute, control=control
    )
    player = report["sim"]["players"][0]
    add_clocks(values, player, control)
    lost = number(player["collected_data"]["resource_lost"]["rage"]["mean"], "rage")
    rampage = values["simc_rampage_per_s"] * SECONDS * 80
    spend = lost - rampage
    if execute:
        cross_check_costs(player, ITERATIONS, spend, rampage)
    else:
        require(abs(spend) < 1e-7, "unexpected non-Rampage spend")
        spend = 0.0
    values.update(simc_spent=lost / SECONDS, simc_execute_spend=spend / SECONDS)
    # One report has both phases. Keep the absent action explicitly zero.
    values.setdefault("simc_execute_dps", 0.0)
    values.setdefault("simc_execute_per_s", 0.0)
    return values


def add_clocks(values, player, control):
    buffs = {b["name"]: b for b in player["buffs"]}
    stats = {a["name"]: a for a in player["stats"]}
    times = []
    for name, (_, spell, _) in BUTTONS.items():
        casts = uptime = 0.0
        if name in control.actions:
            action, buff = stats[name], buffs[name]
            base.check(action, id=spell, compound_amount=0)
            base.check(buff, spell=spell)
            casts = number(action["num_executes"]["mean"], name)
            uptime = buff["uptime"] / 100
            require(
                casts > 0
                and uptime > 0
                and isclose(casts, buff["start_count"])
                and buff.get("refresh_count", 0) == 0,
                f"inconsistent {name} casts and starts",
            )
            times.append(intervals(buff, uptime))
        values[f"simc_{name}_per_s"] = casts / SECONDS
        values[f"simc_{name}_uptime"] = uptime

    # Fréchet bounds per second. Marginal uptimes alone cannot identify
    # simultaneous activity, even with both spells on the same cooldown.
    lower = upper = 0.0
    if len(times) == 2:
        lower = fsum(max(0.0, x + y - 1) for x, y in zip(*times)) / SECONDS
        upper = fsum(min(x, y) for x, y in zip(*times)) / SECONDS
    values.update(simc_overlap_lower=lower, simc_overlap_upper=upper)
