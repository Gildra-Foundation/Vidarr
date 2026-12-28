"""M70 controls with Sudden Death on both sides of the Execute threshold."""

from check_rotation_report import require
import verify_fury_abandon as abandon
import verify_fury_cooldowns as cd
import verify_fury_rotation as base
import verify_fury_sudden as sudden

MODES = (("slayer", 1, 0),)


class Control(abandon.Control):
    aura = "sudden_death"
    extra_auras = ()
    # Full rank 112301 at Live node 90430 on top of abandon.TALENTS[0].
    talents = "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgxAAAAAACABAAAAAAAAAA"

    def validate(self, branch, heroes, execute):
        require(
            self.health in cd.HEALTH
            and not heroes
            and execute
            and (branch, self.recklessness, self.avatar) in MODES,
            "invalid Sudden Death and Reckless Abandon control",
        )

    @property
    def spec_entries(self):
        return (*super().spec_entries, 112301)

    @property
    def auras(self):
        return (*super().auras, self.aura)


def actor(profile, branch, control):
    return base.actor(profile, branch, execute=True, control=control)


def reference(report, profile, branch, control):
    values = sudden.reference(
        report, profile, branch, cd.ITERATIONS, cd.SECONDS, control
    )
    # At full health every Execute requires a stack (checked above).
    # At 15% the report cannot distinguish procced and normal casts.
    del values["simc_sd_consumed_per_s"]
    player = report["sim"]["players"][0]
    cd.add_clocks(values, player, control)
    abandon.add_replacements(values, player)
    return values
