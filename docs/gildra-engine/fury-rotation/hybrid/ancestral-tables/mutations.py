from pathlib import Path
from functools import partial
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

m.SUITES["projected"] = (
    tuple(
        [
            "fury::rotation::hybrid::horizon::slayer::dynamic::projection::",
            "fury::rotation::hybrid::horizon::slayer::dynamic::blood_fury::",
        ]
    ),
    [
        [
            "skip_direct",
            "fury/rotation.rs",
            "full_plate, stacks, mode.slot())?",
            "full_plate, stacks, 0)?",
        ],
        [
            "skip_slayer",
            "fury/rotation/hybrid/horizon/slayer.rs",
            "full_plate, k, mode.slot())?",
            "full_plate, k, 0)?",
        ],
        [
            "skip_white",
            "fury/rotation/hybrid/horizon/slayer/dynamic.rs",
            "damage: compile(&tables, slot)?",
            "damage: compile(&tables, 0)?",
        ],
        [
            "early",
            "fury/rotation/hybrid/horizon/slayer/dynamic.rs",
            "x.racial.live(self.racial) > 0",
            "x.racial.live(self.racial) > 1",
        ],
        [
            "permanent",
            "fury/rotation/hybrid/horizon/slayer/dynamic.rs",
            "x.racial.live(self.racial) > 0",
            "true",
        ],
        [
            "alias",
            "fury/rotation/hybrid/horizon.rs",
            "prepare(&selected, TableMode::Effect(slot))?",
            "prepare(&selected, mode)?",
        ],
        [
            "no_fire",
            "fury/racial.rs",
            "self == Self::Berserking",
            "matches!(self, Self::Berserking|Self::Fireblood)",
        ],
    ],
)
if __name__ == "__main__":
    for _, file, old, new in m.SUITES["projected"][1]:
        m.replace(Path(file).read_text(), old, new)
    m.cargo_test = partial(m.cargo_test, timeout=600)
    raise SystemExit(m.main())
