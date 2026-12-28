"""Thane controls with both damage passives, both cooldowns and Reckless Abandon."""

import verify_fury_passives as passives
import verify_fury_snap as snap

actor = snap.actor
reference = snap.reference

# M70 Live warrior nodes 94808 and 109810, now in the Flashing Skies
# profile with both cooldowns plus Reckless Abandon.
TALENTS = {
    (0, 0): snap.TALENTS[0, 1],
    (1, 0): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAzMGGbDDGzCGAAAYgFYBCDIDgFAAAAAAAAA",
    (0, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAzMGGbDDGzCGAAAYgFYBCAZAsAAAAYAAAAA",
    (1, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAzMGGbDDGzCGAAAYgFYBCDIDgFAAAADAAAA",
}
MODES = passives.MODES


class Control(passives.Control):
    # Keep the passive control's hero entries, but include replacement
    # attacks, Crushing Blow lightning, cooldown auras and both buttons.
    snap_induction = 0
    actions = snap.Control.actions
    spec_entries = snap.Control.spec_entries
    attacks = snap.Control.attacks
    damage_sources = snap.Control.damage_sources
    auras = snap.Control.auras
    bolts = snap.Control.bolts

    @property
    def talents(self):
        return TALENTS[self.strength_of_the_mountain, self.conductivity]
