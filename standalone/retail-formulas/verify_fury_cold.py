"""Independent M70 checks for Cold Steel, Hot Blood and Bloodborne.

The two complete analytical forecasts are required before any native call.
All M70 statistics are aggregate outputs used only for this comparison.
"""

import argparse
import csv
from dataclasses import dataclass
from hashlib import sha256
from io import StringIO
from math import isclose
from pathlib import Path
import sys

import check_rotation_report as report
from check_rotation_report import number, require
import verify_fury_rotation as base

# M70 player.cpp:2575-2706, purchased single-rank nodes 90402 and
# 90401. Their bits are 263/262 for Slayer and 266/265 for Thane in
# the unmodified exports. Both default hero starter entries stay encoded.
TALENTS = {
    (0, 0): base.HERO_TALENTS,
    (1, 0): {
        "slayer": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbjZwAMAAAAAACABgNAAAAAAAAA",
        "thane": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbMDGgBAAAALAIAkBwCAAAAAAAAA",
    },
    (0, 1): {
        "slayer": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbzYwAMAAAAAACABgNAAAAAAAAA",
        "thane": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbGDGgBAAAALAIAkBwCAAAAAAAAA",
    },
    (1, 1): {
        "slayer": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbzMDGgBAAAAAQAIAsBAAAAAAAA",
        "thane": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbmZwAMAAAAYBABgMAWAAAAAAAAA",
    },
}
FLAGS = ("cold_steel", "bloodborne")
BLEED = (
    "gushing_dps",
    "gushing_per_s",
    "gushing_effective_ticks_per_s",
    "gushing_uptime",
)
N, SECONDS = 300, 1200
PHASES = (100, 15)
FORECAST = {h: f"cold-{h}.csv" for h in PHASES}
REFERENCE = {h: f"reference-{h}.csv" for h in PHASES}


@dataclass(frozen=True)
class Control:
    branch: str
    health: int
    flags: tuple[int, int]
    actions = attacks = ()

    @property
    def spec_entries(self):
        return tuple(
            v for v, on in zip((112271, 112270), self.flags, strict=True) if on
        )

    @property
    def auras(self):
        return ("bloodborne",) if self.flags[1] else ()

    @property
    def damage_sources(self):
        return ("gushing_wound",) if self.flags[0] else ()

    @property
    def hero_entries(self):
        return base.HEROES[self.branch]

    @property
    def talents(self):
        return TALENTS[self.flags][self.branch]

    def validate(self, branch, heroes, execute):
        require(
            heroes
            and branch in base.BRANCHES
            and self.branch == branch
            and self.flags in TALENTS
            and self.health in PHASES
            and execute == (self.health == 15),
            "invalid Cold Steel control",
        )

    def actor(self, profile):
        return base.actor(profile, self.branch, True, self.health == 15, control=self)


def check_bloodborne(blocks):
    # Cold Steel changes rage and therefore action rates. Compare Bloodborne
    # only at fixed Cold Steel. The 8 s aura covers every refresh (<= 7.8 s)
    # and Gushing Wound is the sole bleed in this control.
    for pair in base.CASES:
        for cold in (0, 1):
            start = blocks[cold, 0][pair]
            for field, value in blocks[cold, 1][pair].items():
                if field in {
                    "profile",
                    "branch",
                    "grid",
                    "states",
                    "links",
                    "residual",
                    "dps",
                }:
                    continue
                target = float(start[field]) * (1.20 if field == "gushing_dps" else 1)
                unit = 1.11e-6 if field.endswith("_dps") else 1.01e-8
                if field.startswith("executioner_"):
                    unit = 1.01e-12 if field.endswith("_bound") else 1.01e-9
                require(
                    abs(float(value) - target) <= unit, f"{pair} Bloodborne {field}"
                )


def validate_bleed(row, cold, reference):
    prefix = "simc_" if reference else ""
    damage, rate, ticks, uptime = (number(row[prefix + k], k) for k in BLEED)
    bt = "simc_bloodthirst" if reference else "bt"
    require(number(row[f"{bt}_dps"], bt) > 0, "missing direct Bloodthirst damage")
    if not cold:
        require(
            not any((damage, rate, ticks, uptime)), "Gushing Wound without Cold Steel"
        )
        return
    require(
        damage > 0
        and 0 < rate <= number(row[f"{bt}_per_s"], bt)
        and 0 < ticks
        and 0 < uptime <= 1
        and uptime <= 6 * rate + 4e-8
        and abs(2 * ticks - uptime) <= 1.51e-8,
        "Gushing Wound damage, applications or effective ticks",
    )


def groups(path, health, reference=False, *, refined=False):
    """Reuse the hero schema and resource checks on each separate talent block."""
    require(health in PHASES, "health")
    require(not (reference and refined), "M70 has no rage grid")
    label = "heroes-execute" if health == 15 else "heroes"
    name = f"{label}-reference.csv" if reference else f"{label}-5.csv"
    reader = csv.reader(StringIO(path.read_text()), strict=True)
    header = next(reader, [])
    prefix = "simc_" if reference else ""
    bt = "simc_bloodthirst" if reference else "bt"
    extra = {prefix + k for k in BLEED}
    required = {"profile", "branch", f"{bt}_dps", f"{bt}_per_s", *FLAGS, *extra}
    require(len(header) == len(set(header)) and required <= set(header), "columns")
    columns = [k for k in header if k not in FLAGS and k not in extra]
    blocks = {flags: {} for flags in TALENTS}
    for values in reader:
        row = dict(zip(header, values, strict=True))
        require(all(row[k] in ("0", "1") for k in FLAGS), "invalid talent flag")
        flags = tuple(int(row.pop(k)) for k in FLAGS)
        pair = row["profile"], row["branch"]
        require(
            flags in blocks and pair not in blocks[flags],
            "invalid flags or duplicate pair",
        )
        validate_bleed(row, flags[0], reference)
        blocks[flags][pair] = row
    result = {}
    bt_dps = f"{bt}_dps"
    for flags, block in blocks.items():

        def actor(p, b, heroes, execute):
            return Control(b, health, flags).actor(p)

        buf = StringIO()
        writer = csv.DictWriter(buf, fieldnames=columns)
        writer.writeheader()
        for row in block.values():
            # For the base check only, count the triggered bleed once with
            # its parent. Preserve the two original terms for attribution.
            projected = {k: row[k] for k in columns}
            projected[bt_dps] = float(row[bt_dps]) + float(row[prefix + "gushing_dps"])
            writer.writerow(projected)
        cases = report.cases(
            name,
            buf.getvalue().encode(),
            weapon_bins=2 if refined else 1,
            actor_factory=actor,
            expected_grid="Two" if refined else None,
        )
        for key, case in cases.items():
            row = block[key]
            case.update({k: float(row[prefix + k]) for k in BLEED})
            case["parts"].update(bt=float(row[bt_dps]), gushing=case["gushing_dps"])
            if reference:
                case.update(simc_dps=case["total"], simc_se=float(row["simc_se"]), n=N)
        result[flags] = cases
    if not reference:
        check_bloodborne(blocks)
    return result


def reference(data, profile, control, n=N, seconds=SECONDS):
    observed = base.reference(
        data,
        profile,
        control.branch,
        n,
        seconds,
        True,
        control.health == 15,
        control=control,
    )
    (player,) = data["sim"]["players"]
    if control.auras:
        (aura,) = [v for v in player["buffs"] if v["name"] == "bloodborne"]
        base.check(aura, spell=1265406)
        require(aura["uptime"] > 0, "inactive Bloodborne")
    uptime = 0.0
    if control.damage_sources:
        stats = {v["name"]: v for v in player["stats"]}
        wound = stats["gushing_wound"]
        base.check(wound, id=385042, school="physical", type="damage")
        crits = stats["bloodthirst"]["direct_results"]["crit"]["count"]
        base.check(crits, count=n)
        base.check(wound["num_executes"], count=n, sum=crits["sum"])
        base.check(wound["total_tick_time"], count=n)
        # action.cpp:2088 and dot.cpp:656. Only paid tick intervals,
        # including a fractional last tick, excluding any unfinished
        # interval at the fight boundary. num_ticks treats partials as one.
        uptime = wound["total_tick_time"]["mean"] / seconds
        require(
            0 < uptime <= 2 * wound["num_ticks"]["mean"] / seconds + 1e-12,
            "Gushing Wound fractional tick duration",
        )
        # M70's gain table also counts the warm-up. Check its own ratio,
        # without mixing its sample with the measured application count.
        (gain,) = [
            g["rage"] for g in player["gains"] if g["name"] == "cold_steel_hot_blood"
        ]
        require(
            gain["count"] > 0
            and isclose(gain["actual"] + gain["overflow"], 4 * gain["count"]),
            "Cold Steel gross rage per grant",
        )
    observed.update(
        simc_gushing_dps=observed.pop("simc_gushing_wound_dps", 0.0),
        simc_gushing_per_s=observed.pop("simc_gushing_wound_per_s", 0.0),
        simc_gushing_effective_ticks_per_s=uptime / 2,
        simc_gushing_uptime=uptime,
    )
    validate_bleed(observed, control.flags[0], True)
    return observed


def compare(folder, health, binary):
    forecasts = {h: groups(folder / name, h) for h, name in FORECAST.items()}
    base.verify_binary(binary)
    for p, b in base.CASES:
        for flags, block in forecasts[health].items():
            control = Control(b, health, flags)
            text = control.actor(p)
            observed = reference(base.native(binary, text, N, SECONDS), p, control)
            dps = block[p, b]["dps"]
            yield dict(
                profile=p,
                branch=b,
                dps=dps,
                heroes=1,
                **dict(zip(FLAGS, flags, strict=True)),
                **({"execute_phase": 1} if health == 15 else {}),
                **observed,
                n=N,
                seconds=SECONDS,
                seed=base.SEED,
                actor_sha256=sha256(text.encode()).hexdigest(),
                error_pct=100 * (dps / observed["simc_dps"] - 1),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("health", type=int, choices=PHASES)
    parser.add_argument("--simc", type=Path, default=base.SIMC)
    args = parser.parse_args()
    writer = None
    for row in compare(args.folder, args.health, args.simc.resolve()):
        if writer is None:
            writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
            writer.writeheader()
        writer.writerow(row)
        sys.stdout.flush()
