"""External Burst of Power controls on the unchanged Flashing Skies APL."""

from dataclasses import dataclass, field
from math import isclose

from check_rotation_report import number, require
import verify_fury_blast as blast
from verify_fury_cooldowns import ITERATIONS, SECONDS
import verify_fury_rotation as base

actor = blast.actor
# M70 Live warrior node 94807, one purchased rank of entry 117404.
TALENTS = (
    blast.TALENTS[1, 1],
    "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAwALwCEDQGALAAAAAAAAA",
)
MODES = (("thane", 0), ("thane", 1))


@dataclass(frozen=True)
class Control(blast.Control):
    thunder_blast: int = field(default=1, init=False)
    flashing_skies: int = field(default=1, init=False)
    burst_of_power: int

    def validate(self, branch, heroes, execute):
        super().validate(branch, heroes, execute)
        require(
            (branch, self.burst_of_power) in MODES, "invalid Burst of Power control"
        )

    @property
    def hero_entries(self):
        return super().hero_entries + (117404,) * self.burst_of_power

    @property
    def auras(self):
        return super().auras + ("burst_of_power",) * self.burst_of_power

    @property
    def talents(self):
        return TALENTS[self.burst_of_power]


def bounds(data):
    # buff.cpp:2963 counts timeouts, each losing 1–2 stacks. A final
    # unspent pair may be clipped per fight. gain_t includes the warmup,
    # whose BT count cannot exceed one per minimum 750 ms GCD plus one.
    available = 2 * data["simc_power_procs_per_s"] - data["simc_power_wasted_per_s"]
    events = data["simc_power_expire_events_per_s"]
    measured = (
        data["simc_power_consumed_per_s_with_warmup"] * (ITERATIONS + 1) / ITERATIONS
    )
    warmup = (SECONDS // 0.75 + 1) / (SECONDS * ITERATIONS)
    lower = max(0, measured - warmup, available - 2 * events - 2 / SECONDS)
    upper = min(data["simc_bloodthirst_per_s"], measured, available - events)
    expired_min = max(events, available - upper - 2 / SECONDS)
    expired_max = min(2 * events, available - lower)
    require(
        lower <= upper + 1e-10 and expired_min <= expired_max + 1e-10,
        "inconsistent Burst of Power stack accounting",
    )
    return dict(
        simc_power_consumed_lower_per_s=lower,
        simc_power_consumed_upper_per_s=max(lower, upper),
        simc_power_expired_lower_per_s=expired_min,
        simc_power_expired_upper_per_s=max(expired_min, expired_max),
    )


def power_rates(player, control):
    buffs = [b for b in player["buffs"] if b["name"] == "burst_of_power"]
    gains = [g["rage"] for g in player["gains"] if g["name"] == "burst_of_power"]
    require(
        len(buffs) == len(gains) == control.burst_of_power,
        "missing or extra Burst of Power",
    )
    starts = refreshes = events = waste = expires = uptime = count = gross = 0.0
    if control.burst_of_power:
        buff, rage = buffs[0], gains[0]
        base.check(buff, spell=437121)
        starts = number(buff["start_count"], "starts")
        refreshes = number(buff.get("refresh_count", 0), "refreshes")
        events = number(buff.get("overflow_stacks", 0), "overflow events")
        waste = number(buff.get("overflow_total", 0), "waste")
        expires = number(buff.get("expire_count", 0), "expirations")
        uptime = number(buff["uptime"], "uptime") / 100
        count = number(rage["count"], "consumptions")
        gross = rage["actual"] + rage["overflow"]
        require(
            count > 0
            and min(rage["actual"], rage["overflow"]) >= 0
            and isclose(gross, 2 * count),
            "Burst of Power rage",
        )
    return dict(
        simc_power_starts_per_s=starts / SECONDS,
        simc_power_refreshes_per_s=refreshes / SECONDS,
        simc_power_procs_per_s=(starts + refreshes) / SECONDS,
        simc_power_overflow_events_per_s=events / SECONDS,
        simc_power_wasted_per_s=waste / SECONDS,
        simc_power_expire_events_per_s=expires / SECONDS,
        simc_power_uptime=uptime,
        simc_power_consumed_per_s_with_warmup=count / SECONDS,
        simc_power_rage_per_s_with_warmup=gross / SECONDS,
    )


def reference(report, profile, branch, control):
    values = blast.reference(report, profile, branch, control)
    values.update(power_rates(report["sim"]["players"][0], control))
    values.update(bounds(values))
    return values
