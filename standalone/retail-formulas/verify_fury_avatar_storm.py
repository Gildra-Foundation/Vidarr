"""Independent, reduced Thane controls for manual and background Avatar.

Both sides omit Improved Raging Blow (112259) and Wrath and Fury (112255)
from the standard specialization talents. Flashing Skies stays active.
Only the Avatar of the Storm selection changes within each pair.
"""

from dataclasses import dataclass, field

from check_rotation_report import number, require
import verify_fury_blast as blast
import verify_fury_cooldowns as cd
import verify_fury_rotation as base

actor = blast.actor
PROC = "avatar_avatar_of_the_storm"

# M70 Live warrior tree. Flashing Skies stays active. Capacitance and
# Storm Surge stay disabled in both builds.
TALENTS = {
    (0, 0): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAwwYbYwwCGAAAYgFYBCAZAsAAAAAAAAA",
    (0, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAwwYbYwwCGAAAYgFYBaAIDgFAAAAAAAAA",
}
MODES = tuple(("thane", *flags) for flags in TALENTS)


@dataclass(frozen=True)
class Control(blast.Control):
    thunder_blast: int = field(init=False, default=1)
    flashing_skies: int = field(init=False, default=1)
    capacitance: int
    avatar_of_the_storm: int
    exclude_spec = (112259, 112255)
    spec_entries = (112285,)
    actions = ("avatar",)
    auras = ("avatar", "thunder_blast")

    def validate(self, branch, heroes, execute):
        super().validate(branch, heroes, execute)
        require(
            (branch, self.capacitance, self.avatar_of_the_storm) in MODES,
            "invalid Avatar of the Storm control",
        )

    @property
    def hero_entries(self):
        return (
            *super().hero_entries,
            *((117402,) if self.avatar_of_the_storm else ()),
        )

    @property
    def talents(self):
        return TALENTS[self.capacitance, self.avatar_of_the_storm]

    @property
    def background_actions(self):
        return (PROC,) if self.avatar_of_the_storm else ()


METRICS = {
    "simc_avatar_per_s",
    "simc_avatar_procs_per_s",
    "simc_avatar_uptime",
    "simc_avatar_starts_per_s",
    "simc_avatar_expirations_per_s",
    "simc_blast_from_avatar_per_s",
    "simc_blast_overflow_events_per_s",
}


def check_duration(values, control):
    """Check uptime without equating starts to executions or using warmup."""
    starts = values["simc_avatar_starts_per_s"]
    clipped = starts - values["simc_avatar_expirations_per_s"]
    manual = values["simc_avatar_per_s"]
    procs = values["simc_avatar_procs_per_s"]
    uptime = values["simc_avatar_uptime"]
    extra = uptime - 20 * manual - 4 * procs
    # sc_warrior.cpp:1811,2386 and buff.cpp:2292. A second simultaneous
    # proc extends the first. Hard casts can extend either. A proc cannot
    # occur while the aura is already active. At most one unfinished aura.
    require(
        0 < manual <= 1 / 90 + 1e-10
        and 0 < uptime <= 1
        and max(manual, procs / 2) <= starts + 1e-10
        and starts <= manual + procs + 1e-10
        and -1e-10 <= clipped <= 1 / cd.SECONDS + 1e-10
        and (procs > 0) == bool(control.avatar_of_the_storm)
        and procs <= values["simc_lightning_per_s"] + 1e-10
        and values["simc_avatar_expirations_per_s"] >= 0,
        "inconsistent Avatar activations",
    )
    # No Capacitance. A background window begins with at most 8 s
    # (both bolts proc) and can gain 20 s from one hard cast.
    max_window = 20 + 8 * control.avatar_of_the_storm
    require(
        -max_window * max(0, clipped) - 1e-10 <= extra <= 1e-10,
        "inconsistent Avatar duration",
    )


def reference(report, profile, branch, control):
    player = report["sim"]["players"][0]
    stats = {s["name"]: s for s in player["stats"]}
    buffs = {b["name"]: b for b in player["buffs"]}

    def executions(name):
        require(name in stats, f"missing Avatar action {name}")
        base.check(stats[name], id=107574, compound_amount=0)
        return number(stats[name]["num_executes"]["mean"], name)

    manual = executions("avatar")
    procs = executions(PROC) if control.avatar_of_the_storm else 0
    # Each hard cast with 117402 attempts two charges as one trigger.
    # The second stack has no separate start or refresh count.
    paired = manual * control.avatar_of_the_storm
    values = blast.reference(report, profile, branch, control, double_grants=paired)
    avatar = buffs["avatar"]
    base.check(avatar, spell=107574)
    require(avatar.get("refresh_count", 0) == 0, "unexpected Avatar refresh")
    uptime = number(avatar["uptime"], "Avatar uptime") / 100
    cd.intervals(avatar, uptime)
    values.update(
        simc_avatar_per_s=manual / cd.SECONDS,
        simc_avatar_procs_per_s=procs / cd.SECONDS,
        simc_avatar_starts_per_s=number(avatar["start_count"], "Avatar starts")
        / cd.SECONDS,
        simc_avatar_expirations_per_s=number(
            avatar.get("expire_count", 0), "Avatar expirations"
        )
        / cd.SECONDS,
        simc_avatar_uptime=uptime,
        simc_blast_from_avatar_per_s=2 * paired / cd.SECONDS,
        simc_blast_overflow_events_per_s=number(
            buffs["thunder_blast"].get("overflow_stacks", 0), "Blast overflow"
        )
        / cd.SECONDS,
    )
    check_duration(values, control)
    return values
