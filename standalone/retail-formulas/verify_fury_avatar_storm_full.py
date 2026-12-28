"""Thane controls including Improved Raging Blow (112259) and Wrath and Fury (112255).

Both sides retain Flashing Skies and manual Avatar. The only difference
within a pair is Avatar of the Storm. No Capacitance or Storm Surge.
"""

from dataclasses import dataclass

import verify_fury_avatar_storm as reduced

actor = reduced.actor
reference = reduced.reference
MODES = reduced.MODES

# M70 Live warrior tree with the complete baseline specialization list.
TALENTS = {
    (0, 0): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwwCGAAAYgFYBCAZAsAAAAAAAAA",
    (0, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwwCGAAAYgFYBaAIDgFAAAAAAAAA",
}


@dataclass(frozen=True)
class Control(reduced.Control):
    exclude_spec = ()

    @property
    def talents(self):
        return TALENTS[self.capacitance, self.avatar_of_the_storm]
