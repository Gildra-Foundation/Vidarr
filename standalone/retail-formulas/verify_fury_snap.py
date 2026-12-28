"""External controls for the Snap Induction and Flashing Skies choice."""

from dataclasses import dataclass

from check_rotation_report import require
import verify_fury_abandon as abandon
import verify_fury_blast as blast
import verify_fury_cooldowns as cd
import verify_fury_rotation as base

# M70 Live warrior tree. Nodes 90388, 90412 and 90415 add Reckless
# Abandon, Recklessness and Avatar to the existing Thunder Blast control.
# Node 94797 is empty, choice 1 (Snap), or choice 0 (Flashing Skies).
TALENTS = {
    (0, 0): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAzMGGbDDGzCGAAAYgFAEAyAYBAAAAAAAA",
    (1, 0): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAzMGGbDDGzCGAAAYgFYDCAZAsAAAAAAAAA",
    (0, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAzMGGbDDGzCGAAAYgFYBCAZAsAAAAAAAAA",
}
MODES = tuple(("thane", *flags) for flags in TALENTS)
BOLTS = (*blast.BOLTS, base.CRUSHING_LIGHTNING)
SOURCES = {
    "simc_blast_from_snap_per_s",
    "simc_blast_from_bloodthirst_and_bloodbath_per_s",
    "simc_blast_forced_lightning_per_s",
    "simc_blast_random_lightning_per_s",
}


@dataclass(frozen=True)
class Control:
    health: int
    snap_induction: int
    flashing_skies: int

    thunder_blast = 1
    actions = tuple(cd.BUTTONS)
    spec_entries = (*cd.Control(100, 1, 1).spec_entries, 119139)
    attacks = (*abandon.ATTACKS, "thunder_blast")
    damage_sources = (*abandon.Control.damage_sources, "thunder_blast")
    auras = (*actions, "thunder_blast")
    bolts = BOLTS

    def validate(self, branch, heroes, execute):
        require(
            heroes
            and self.health in cd.HEALTH
            and execute == (self.health == 15)
            and (branch, self.snap_induction, self.flashing_skies) in MODES,
            "invalid Snap Induction control",
        )

    @property
    def hero_entries(self):
        choice = (
            (118833,)
            if self.snap_induction
            else (117394,) if self.flashing_skies else ()
        )
        return (*base.HEROES["thane"], 117382, *choice)

    @property
    def talents(self):
        return TALENTS[self.snap_induction, self.flashing_skies]


def actor(profile, branch, control):
    return blast.actor(profile, branch, control)


def sources(values, control):
    # sc_warrior.cpp:7170 always grants one on Recklessness, including
    # overflow. The aura does not identify which 35% checks succeeded.
    snap = control.snap_induction * values["simc_recklessness_per_s"]
    regular = values["simc_blast_granted_per_s"] - snap
    trials = values["simc_bloodthirst_per_s"] + values["simc_bloodbath_per_s"]
    require(-1e-10 <= regular <= trials + 1e-10, "impossible regular Blast grants")
    # sc_warrior.cpp:4026–4040 both sources share a single child action.
    # Split the count using the guaranteed hit, never split total damage.
    forced = control.flashing_skies * values["simc_thunder_blast_per_s"]
    random = values[f"simc_{blast.BOLT}_per_s"] - forced
    require(
        -1e-10 <= random <= values["simc_thunder_blast_per_s"] + 1e-10,
        "impossible Blast lightning count",
    )
    return dict(
        simc_blast_from_snap_per_s=snap,
        simc_blast_from_bloodthirst_and_bloodbath_per_s=max(0.0, regular),
        simc_blast_forced_lightning_per_s=forced,
        simc_blast_random_lightning_per_s=max(0.0, random),
    )


def reference(report, profile, branch, control):
    values = blast.reference(report, profile, branch, control)
    player = report["sim"]["players"][0]
    cd.add_clocks(values, player, control)
    abandon.add_replacements(values, player)
    values.update(sources(values, control))
    return values
