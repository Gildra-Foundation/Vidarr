"""Measure natural Avatar expirations for the fixed Storm Surge controls."""

from dataclasses import dataclass, field

from check_rotation_report import number, require
import verify_fury_cooldowns as cd
import verify_fury_surge as surge

actor = surge.actor

# M70 Live warrior node 109809, entry 136068. Storm Surge (109811)
# remains active with either side of the choice node 94797.
TALENTS = {
    (1, 0): surge.TALENTS[1, 1],
    (1, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAzMGGbDDGzCGAAAYgFYDCAZAsAAAAMGAAAA",
    (0, 0): surge.TALENTS[0, 1],
    (0, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAzMGGbDDGzCGAAAYgFYBCAZAsAAAAMGAAAA",
}
MODES = tuple(("thane", *flags) for flags in TALENTS)
METRICS = {
    "simc_avatar_expirations_per_s",
    "simc_avatar_extensions_lower_per_s",
    "simc_avatar_extensions_upper_per_s",
}


@dataclass(frozen=True)
class Control(surge.Control):
    storm_surge: int = field(init=False, default=1)
    capacitance: int

    def validate(self, branch, heroes, execute):
        super().validate(branch, heroes, execute)
        require(
            (branch, self.snap_induction, self.capacitance) in MODES,
            "invalid Capacitance control",
        )

    @property
    def hero_entries(self):
        return (*super().hero_entries, *((136068,) if self.capacitance else ()))

    @property
    def talents(self):
        return TALENTS[self.snap_induction, self.capacitance]


def extension_bounds(values, control):
    """Bound applications when the final active aura is cut by the time limit."""
    starts = values["simc_avatar_per_s"]
    expirations = values["simc_avatar_expirations_per_s"]
    clipped = starts - expirations
    uptime = values["simc_avatar_uptime"]
    extra = uptime - 20 * starts
    # buff.cpp:2292,2965. A positive extension reschedules the expiration
    # without starting or refreshing the aura. At most one outstanding
    # expiration per fight. The opening cast is included in starts.
    require(
        expirations >= 0
        and -1e-10 <= clipped <= 1 / cd.SECONDS + 1e-10
        and uptime >= 20 * expirations - 1e-10,
        "inconsistent Avatar expiration count",
    )
    if control.capacitance:
        # sc_warrior.cpp:4044 adds 2 s only while active. Even with Storm
        # Surge the shortest Blast cooldown on these profiles exceeds 2 s,
        # so remaining time never exceeds 22 s, including the first grant.
        lower = max(0.0, extra / 2)
        upper = min(
            values["simc_thunder_blast_per_s"], (extra + 22 * max(0.0, clipped)) / 2
        )
        require(lower <= upper + 1e-10, "impossible Avatar extension count")
    else:
        require(extra <= 1e-10, "unexpected Avatar extension")
        lower = upper = 0.0
    return dict(
        simc_avatar_extensions_lower_per_s=lower,
        simc_avatar_extensions_upper_per_s=max(lower, upper),
    )


def reference(report, profile, branch, control):
    values = surge.reference(report, profile, branch, control)
    player = report["sim"]["players"][0]
    (avatar,) = [buff for buff in player["buffs"] if buff["name"] == "avatar"]
    values["simc_avatar_expirations_per_s"] = (
        number(avatar.get("expire_count", 0), "Avatar expirations") / cd.SECONDS
    )
    values.update(extension_bounds(values, control))
    return values
