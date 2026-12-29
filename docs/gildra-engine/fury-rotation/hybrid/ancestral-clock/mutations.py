from pathlib import Path
from functools import partial
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

m.SUITES["joint_rating"] = (
    tuple(["fury::rotation::hybrid::horizon::slayer::dynamic::projection::"]),
    [
        [
            "biased",
            "fury/rotation/hybrid/horizon/slayer/dynamic/step.rs",
            "weights([0.5, 0.5], draw)",
            "weights([0.7, 0.3], draw)",
        ],
        [
            "invert",
            "fury/rotation/hybrid/horizon/slayer/dynamic/step.rs",
            "branch.x.racial.second = i == 1",
            "branch.x.racial.second = i == 0",
        ],
        [
            "stale",
            "fury/rotation/hybrid/horizon/slayer/dynamic/racial.rs",
            "if self.second && self.live(RacialAction::AncestralCall) == 0",
            "if false",
        ],
        [
            "before_queue",
            "fury/rotation/hybrid/horizon/slayer/dynamic/racial.rs",
            "                _ => false,",
            "                _ => true,",
        ],
        [
            "miss_reck",
            "fury/rotation/hybrid/horizon/slayer/dynamic/racial.rs",
            "Some(super::Action::Recklessness) => x.cooldown == 0",
            "Some(super::Action::Recklessness) => false",
        ],
        [
            "always_fast",
            "fury/rotation/hybrid/horizon/slayer/dynamic.rs",
            "self.haste_slot == Some(x.racial.second)",
            "self.haste_slot.is_some()",
        ],
        [
            "first_stats",
            "fury/rotation/hybrid/horizon/slayer/dynamic.rs",
            ".get(usize::from(x.racial.second))",
            ".first()",
        ],
        [
            "first_haste",
            "fury/rotation/hybrid/horizon/slayer/dynamic.rs",
            "haste_slot = Some(slot == 2)",
            "haste_slot = Some(false)",
        ],
        [
            "reroll",
            "fury/rotation/hybrid/horizon/slayer/dynamic/racial.rs",
            "&& x.racial.remaining == 0",
            "&& true",
        ],
    ],
)
if __name__ == "__main__":
    for _, file, old, new in m.SUITES["joint_rating"][1]:
        m.replace(Path(file).read_text(), old, new)
    m.cargo_test = partial(m.cargo_test, timeout=600)
    raise SystemExit(m.main())
