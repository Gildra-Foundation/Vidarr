"""Burst of Power controls on the full Avatar of the Storm actor."""

from dataclasses import dataclass, field

from check_rotation_report import require
import verify_fury_avatar_storm_full as storm
import verify_fury_power as power

actor = storm.actor
MODES = power.MODES
# M70 Live warrior tree. Select one additional rank on node 94807.
TALENTS = (
    storm.TALENTS[0, 1],
    "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwwCGAAAYgFYBaMAZAsAAAAAAAAA",
)


@dataclass(frozen=True)
class Control(storm.Control):
    capacitance: int = field(default=0, init=False)
    avatar_of_the_storm: int = field(default=1, init=False)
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


def reference(report, profile, branch, control):
    values = storm.reference(report, profile, branch, control)
    values.update(power.power_rates(report["sim"]["players"][0], control))
    values.update(power.bounds(values))
    return values
