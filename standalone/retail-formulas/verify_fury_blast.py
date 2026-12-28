"""Independent Mountain Thane controls. No model input or executable calls."""

from dataclasses import dataclass
from math import fsum, isclose

from check_rotation_report import number, require
import verify_fury_rotation as base
from verify_fury_cooldowns import HEALTH, ITERATIONS, SECONDS
from verify_fury_sudden import cross_check_costs

# M70 Live warrior tree. Node 94785 is fully selected (1100).
# Node 94797 is choice 0, Flashing Skies (110100), not Snap Induction.
TALENTS = {
    (0, 0): base.HERO_TALENTS["thane"],
    (1, 0): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAwALAIAkBwCAAAAAAAAA",
    (1, 1): "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAwALwCEAyAYBAAAAAAAA",
}
MODES = tuple(("thane", *flags) for flags in TALENTS)
BOLT = "lightning_strike_thunder_blast"
BOLTS = (*base.LIGHTNING, base.EXECUTE_LIGHTNING, BOLT)


@dataclass(frozen=True)
class Control:
    health: int
    thunder_blast: int
    flashing_skies: int
    actions = ()
    spec_entries = ()
    bolts = BOLTS

    def validate(self, branch, heroes, execute):
        require(
            heroes
            and self.health in HEALTH
            and execute == (self.health == 15)
            and (branch, self.thunder_blast, self.flashing_skies) in MODES,
            "invalid Thunder Blast control",
        )

    @property
    def hero_entries(self):
        return (
            *base.HEROES["thane"],
            *(
                entry
                for entry, active in [
                    (117382, self.thunder_blast),
                    (117394, self.flashing_skies),
                ]
                if active
            ),
        )

    @property
    def talents(self):
        return TALENTS[self.thunder_blast, self.flashing_skies]

    @property
    def attacks(self):
        return ("thunder_blast",) if self.thunder_blast else ()

    damage_sources = attacks
    auras = attacks


def actor(profile, branch, control):
    return base.actor(
        profile, branch, heroes=True, execute=control.health == 15, control=control
    )


def buff_rates(player, control, double_grants=0.0):
    starts = refreshes = overflow = expires = uptime = 0.0
    if control.thunder_blast:
        (buff,) = [b for b in player["buffs"] if b["name"] == "thunder_blast"]
        base.check(buff, spell=435615)
        starts = number(buff["start_count"], "starts")
        refreshes = number(buff.get("refresh_count", 0), "refreshes")
        overflow = number(buff.get("overflow_total", 0), "overflow")
        expires = number(buff.get("expire_count", 0), "expirations")
        uptime = buff["uptime"] / 100
        # Only a two-stack grant can waste two in one overflow event.
        events = number(buff.get("overflow_stacks", 0), "overflow events")
        require(
            events <= overflow + 1e-10
            and overflow <= events + min(events, double_grants) + 1e-10,
            "invalid stack overflow",
        )
    return dict(
        simc_blast_starts_per_s=starts / SECONDS,
        simc_blast_refreshes_per_s=refreshes / SECONDS,
        simc_blast_granted_per_s=(starts + refreshes + double_grants) / SECONDS,
        simc_blast_wasted_per_s=overflow / SECONDS,
        simc_blast_expire_events_per_s=expires / SECONDS,
        simc_blast_uptime=uptime,
    )


def expiry_bounds(values):
    # sc_warrior.cpp:4042 consumes one stack per 435222. buff.cpp:2963
    # counts expiry events, not lost stacks. Each timeout loses 1–2 and
    # the fixed time boundary may leave a further 0–2 unused.
    remaining = (
        values["simc_blast_granted_per_s"]
        - values["simc_blast_wasted_per_s"]
        - values["simc_thunder_blast_per_s"]
    )
    events = values["simc_blast_expire_events_per_s"]
    lower = max(events, remaining - 2 / SECONDS)
    upper = min(remaining, 2 * events)
    require(0 <= lower <= upper + 1e-10, "inconsistent Thunder Blast stack accounting")
    return dict(
        simc_blast_expired_lower_per_s=lower,
        simc_blast_expired_upper_per_s=max(lower, upper),
    )


def grant(player, name, rate):
    if not rate:
        return 0.0
    (rage,) = [g["rage"] for g in player["gains"] if g["name"] == name]
    count = number(rage["count"], name)
    # gain_t keeps the warmup. Compare gross rage per grant, not total
    # gain_t amounts to counts computed on the 300 measured fights.
    discarded = count * (ITERATIONS + 1) - rate * SECONDS * ITERATIONS
    require(
        count > 0
        and round(discarded) >= 0
        and isclose(discarded, round(discarded), abs_tol=1e-6)
        and rage["actual"] >= 0
        and rage["overflow"] >= 0,
        f"{name} rage grants",
    )
    return (rage["actual"] + rage["overflow"]) / count


def reference(report, profile, branch, control, *, double_grants=0.0):
    execute = control.health == 15
    values = base.reference(
        report,
        profile,
        branch,
        ITERATIONS,
        SECONDS,
        heroes=True,
        execute=execute,
        control=control,
    )
    player = report["sim"]["players"][0]
    stats = {s["name"]: s for s in player["stats"]}
    base.check(stats["thunder_clap"], id=6343)
    if control.thunder_blast:
        base.check(stats["thunder_blast"], id=435222)
    # Only Thane is measured, hence no Slayer or Executioner statistics.
    for field in (
        "executioner_fraction",
        "executioner_mean_stacks",
        "slayers_strike_dps",
        "slayers_strike_per_s",
    ):
        require(values.pop("simc_" + field, 0) == 0, "unexpected Slayer action")
    for action in ("execute", "thunder_blast", base.EXECUTE_LIGHTNING, BOLT):
        for unit in ("dps", "per_s"):
            values.setdefault(f"simc_{action}_{unit}", 0.0)
    values.update(buff_rates(player, control, double_grants))
    values.update(expiry_bounds(values))
    for action in ("thunder_clap", "thunder_blast"):
        values[f"simc_{action}_rage_per_cast_with_warmup"] = grant(
            player, action, values[f"simc_{action}_per_s"]
        )
    for unit in ("dps", "per_s"):
        values[f"simc_lightning_{unit}"] = fsum(
            values[f"simc_{bolt}_{unit}"] for bolt in control.bolts
        )
    spent = number(player["collected_data"]["resource_lost"]["rage"]["mean"], "rage")
    rampage = 80 * values["simc_rampage_per_s"] * SECONDS
    if execute:
        cross_check_costs(player, ITERATIONS, spent - rampage, rampage)
    else:
        require(isclose(spent, rampage), "unexpected non-Rampage spend")
    values.update(
        simc_spent=spent / SECONDS,
        simc_execute_spend=(spent - rampage) / SECONDS if execute else 0.0,
    )
    return values
