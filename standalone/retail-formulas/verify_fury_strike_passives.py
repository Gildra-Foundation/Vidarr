"""Independent M70 checks for Barbaric Training and Crushing Force.

The measurement wrapper freezes both health phases before invoking this
verifier. The baseline uses the same fixed enemy and APL as all variants.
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

# M70 save_profiles=1 on the control actors. The node identifiers are
# 90347 and 108686. The active hero branch is unchanged by both additions.
TALENTS = {
    (0, 0): base.HERO_TALENTS,
    (1, 0): {
        "slayer": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAADDAAjxwYbYwAMAAAAAACABgNAAAAAAAAA",
        "thane": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYYYAAYMGGbDDGgBAAAALAIAkBwCAAAAAAAAA",
    },
    (0, 1): {
        "slayer": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYMGGbDDGgBAAAAAQAIAsBAMAAAAAAA",
        "thane": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYADAAjxwYbYwAMAAAAYBABgMAWAAGAAAAAAA",
    },
    (1, 1): {
        "slayer": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAADDAAjxwYbYwAMAAAAAACABgNAgBAAAAAA",
        "thane": "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAYYYAAYMGGbDDGgBAAAALAIAkBwCAwAAAAAAA",
    },
}
FLAGS = ("barbaric_training", "crushing_force")
N, SECONDS = 300, 1200
PHASES = (100, 15)


@dataclass(frozen=True)
class Control:
    branch: str
    health: int
    flags: tuple[int, int]
    spec_entries = actions = attacks = auras = damage_sources = ()

    @property
    def class_ranks(self):
        return {
            key: 1 for key, v in zip((112209, 134226), self.flags, strict=True) if v
        }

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
            "invalid strike control",
        )

    def actor(self, profile):
        return base.actor(profile, self.branch, True, self.health == 15, control=self)


def groups(path, health, reference=False):
    """Reuse the full hero verifier separately for each pair of switches."""
    require(health in PHASES, "health")
    label = "heroes-execute" if health == 15 else "heroes"
    name = f"{label}-reference.csv" if reference else f"{label}-5.csv"
    reader = csv.reader(StringIO(path.read_text()), strict=True)
    header = next(reader, [])
    require(len(header) == len(set(header)) and set(FLAGS) <= set(header), "columns")
    columns = [k for k in header if k not in FLAGS]
    parts = {flags: StringIO() for flags in TALENTS}
    writers = {
        flags: csv.DictWriter(buf, fieldnames=columns) for flags, buf in parts.items()
    }
    for writer in writers.values():
        writer.writeheader()
    fixed = {}
    changed = {"dps", "simc_dps", "simc_se", "actor_sha256", "error_pct"}
    for key in ("bt", "ww", "tc", "rb"):
        changed.add(f"{key}_dps")
        changed.update(f"simc_{name}_dps" for name in report.COMPONENTS[key])
    for values in reader:
        row = dict(zip(header, values, strict=True))
        flags = tuple(int(row.pop(k)) for k in FLAGS)
        require(flags in writers, "unexpected switches")
        pair = row["profile"], row["branch"]
        # These damage modifiers cannot affect the physical law. In the
        # independent controls a common seed also preserves the cast counts.
        terms = {k: v for k, v in row.items() if k not in changed}
        require(
            terms == fixed.setdefault(pair, terms),
            f"{pair} changed frequency or unrelated source",
        )
        writers[flags].writerow(row)
    result = {}
    for flags, buf in parts.items():

        def actor(p, b, heroes, execute):
            return Control(b, health, flags).actor(p)

        result[flags] = report.cases(name, buf.getvalue().encode(), actor_factory=actor)
    return result


def compare(path, health, binary):
    forecasts = groups(path, health)
    base.verify_binary(binary)
    for p, b in base.CASES:
        for flags, block in forecasts.items():
            control = Control(b, health, flags)
            text = control.actor(p)
            observed = base.reference(
                base.native(binary, text, N, SECONDS),
                p,
                b,
                N,
                SECONDS,
                True,
                health == 15,
                control=control,
            )
            dps = block[p, b]["dps"]
            yield dict(
                profile=p,
                branch=b,
                dps=dps,
                heroes=1,
                **dict(zip(FLAGS, flags)),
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
    parser.add_argument("predictions", type=Path)
    parser.add_argument("health", type=int, choices=PHASES)
    parser.add_argument("--simc", type=Path, default=base.SIMC)
    args = parser.parse_args()
    writer = None
    for row in compare(args.predictions, args.health, args.simc.resolve()):
        if writer is None:
            writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
            writer.writeheader()
        writer.writerow(row)
        sys.stdout.flush()
