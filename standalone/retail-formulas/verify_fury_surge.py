"""External Storm Surge controls on the two mandatory Thane choices."""

from dataclasses import dataclass, field

from check_rotation_report import require
import verify_fury_snap as snap

actor = snap.actor
reference = snap.reference

# M70 Live warrior node 109811, entry 136070, full rank. The other
# selection is node 94797, with exactly one of its two entries active.
TALENTS = {
    (1, 0): snap.TALENTS[1, 0],
    (1, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAzMGGbDDGzCGAAAYgFYDCAZAsAAAAwAAAAA",
    (0, 0): snap.TALENTS[0, 1],
    (0, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAzMGGbDDGzCGAAAYgFYBCAZAsAAAAwAAAAA",
}
MODES = tuple(("thane", *flags) for flags in TALENTS)


@dataclass(frozen=True)
class Control(snap.Control):
    flashing_skies: int = field(init=False)
    storm_surge: int

    def __post_init__(self):
        object.__setattr__(self, "flashing_skies", 1 - self.snap_induction)

    def validate(self, branch, heroes, execute):
        super().validate(branch, heroes, execute)
        require(
            (branch, self.snap_induction, self.storm_surge) in MODES,
            "invalid Storm Surge control",
        )

    @property
    def hero_entries(self):
        return (*super().hero_entries, *((136070,) if self.storm_surge else ()))

    @property
    def talents(self):
        return TALENTS[self.snap_induction, self.storm_surge]
