"""Independent M70 checks for Ragedrinker and Scent of Blood on both Fury lists.

Both frozen health phases are mandatory before any native process can start.
No native output is used in forecasting or selecting a talent configuration.
"""

import argparse
import csv
from dataclasses import dataclass
from hashlib import sha256
from io import StringIO
from pathlib import Path
import sys

import check_rotation_report as report
from check_rotation_report import require
import verify_fury_rotation as base

# M70 player.cpp:2575-2706, purchased single-rank nodes 109962 and
# 109969. In the baseline exports they start at bits 383/390 for Slayer
# and 394/401 for Thane, counting from zero.
TALENTS = {
    (0, 0): base.HERO_TALENTS,
    (1, 0): {
        "slayer": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGgBAAAAAQAIAsBAAAAgBAAA",
        "thane": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAAYBABgMAWAAAAAwAAAA",
    },
    (0, 1): {
        "slayer": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGgBAAAAAQAIAsBAAAAAADAA",
        "thane": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAAYBABgMAWAAAAAAgBAA",
    },
    (1, 1): {
        "slayer": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGgBAAAAAQAIAsBAAAAgBYAA",
        "thane": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAAYBABgMAWAAAAAwAMAA",
    },
}
FLAGS = ("ragedrinker", "scent_of_blood")
N, SECONDS = 300, 1200
PHASES = (100, 15)
FORECAST = {h: f"blood-{h}.csv" for h in PHASES}
REFERENCE = {h: f"reference-{h}.csv" for h in PHASES}


@dataclass(frozen=True)
class Control:
    branch: str
    health: int
    flags: tuple[int, int]
    actions = attacks = damage_sources = ()

    @property
    def spec_entries(self):
        return tuple(
            v for v, on in zip((136447, 136454), self.flags, strict=True) if on
        )

    @property
    def auras(self):
        return tuple(v for v, on in zip(FLAGS, self.flags, strict=True) if on)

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
            "invalid blood talent control",
        )

    def actor(self, profile):
        return base.actor(profile, self.branch, True, self.health == 15, control=self)


def check_changes(blocks):
    # Both passives affect only their own strike rewards. They do not
    # change the physical law. Check up to one last printed unit.
    for pair in base.CASES:
        start = blocks[0, 0][pair]
        for (rage, scent), cases in blocks.items():
            row = cases[pair]
            for field, value in row.items():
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
                other = start
                if field in ("rb_dps", "bt_dps"):
                    source, cap = (
                        ((rage, 0), 1.10) if field == "rb_dps" else ((0, scent), 1.20)
                    )
                    other = blocks[source][pair]
                    if any(source):
                        require(
                            float(start[field])
                            < float(value)
                            <= cap * float(start[field]) + 1.2e-6,
                            f"{pair} missing or excessive {field} modifier",
                        )
                unit = 1e-8
                if field.endswith("_dps"):
                    unit = 1e-6
                elif field.startswith("executioner_"):
                    unit = 1e-12 if field.endswith("_bound") else 1e-9
                require(
                    abs(float(value) - float(other[field])) <= 1.001 * unit,
                    f"{pair} unexpected change to {field}",
                )


def groups(path, health, reference=False):
    """Use the ordinary hero checks for each complete four-profile block."""
    require(health in PHASES, "health")
    label = "heroes-execute" if health == 15 else "heroes"
    name = f"{label}-reference.csv" if reference else f"{label}-5.csv"
    reader = csv.reader(StringIO(path.read_text()), strict=True)
    header = next(reader, [])
    require(len(header) == len(set(header)) and set(FLAGS) <= set(header), "columns")
    columns = [k for k in header if k not in FLAGS]
    blocks = {flags: {} for flags in TALENTS}
    for values in reader:
        row = dict(zip(header, values, strict=True))
        flags = tuple(int(row.pop(k)) for k in FLAGS)
        pair = row["profile"], row["branch"]
        require(
            flags in blocks and pair not in blocks[flags],
            "invalid flags or duplicate pair",
        )
        blocks[flags][pair] = row
    result = {}
    for flags, block in blocks.items():

        def actor(p, b, heroes, execute):
            return Control(b, health, flags).actor(p)

        buf = StringIO()
        writer = csv.DictWriter(buf, fieldnames=columns)
        writer.writeheader()
        writer.writerows(block.values())
        result[flags] = report.cases(name, buf.getvalue().encode(), actor_factory=actor)
    if not reference:
        check_changes(blocks)
    return result


def compare(folder, health, binary):
    forecasts = {h: groups(folder / name, h) for h, name in FORECAST.items()}
    base.verify_binary(binary)
    for p, b in base.CASES:
        for flags, block in forecasts[health].items():
            control = Control(b, health, flags)
            text = control.actor(p)
            data = base.native(binary, text, N, SECONDS)
            observed = base.reference(
                data, p, b, N, SECONDS, True, health == 15, control=control
            )
            buffs = {v["name"]: v for v in data["sim"]["players"][0]["buffs"]}
            for aura in control.auras:
                base.check(
                    buffs[aura],
                    spell={"ragedrinker": 1265403, "scent_of_blood": 1265399}[aura],
                )
                require(buffs[aura]["uptime"] > 0, f"inactive {aura}")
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
