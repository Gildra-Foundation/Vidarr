"""Fixed-action Mountain Thane controls with two optional damage modifiers."""

from dataclasses import dataclass, field

from check_rotation_report import require
import verify_fury_blast as blast

actor = blast.actor
reference = blast.reference

# M70 Live warrior trait nodes 94808 and 109810, both full single ranks.
# The list, action IDs, rage mechanics and charge accounting are identical
# to the Flashing Skies control without cooldowns.
TALENTS = {
    (0, 0): blast.TALENTS[1, 1],
    (1, 0): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAwALwCEGQGALAAAAAAAAA",
    (0, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAwALwCEAyAYBAAAwAAAAA",
    (1, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAwALwCEGQGALAAAAGAAAA",
}
MODES = tuple(("thane", *flags) for flags in TALENTS)


@dataclass(frozen=True)
class Control(blast.Control):
    thunder_blast: int = field(default=1, init=False)
    flashing_skies: int = field(default=1, init=False)
    strength_of_the_mountain: int
    conductivity: int

    def validate(self, branch, heroes, execute):
        super().validate(branch, heroes, execute)
        require(
            (branch, self.strength_of_the_mountain, self.conductivity) in MODES,
            "invalid passive control",
        )

    @property
    def hero_entries(self):
        return (
            *super().hero_entries,
            *(
                entry
                for entry, active in [
                    (117405, self.strength_of_the_mountain),
                    (136069, self.conductivity),
                ]
                if active
            ),
        )

    @property
    def talents(self):
        return TALENTS[self.strength_of_the_mountain, self.conductivity]
