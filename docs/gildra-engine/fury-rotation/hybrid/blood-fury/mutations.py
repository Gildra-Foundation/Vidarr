"""Compile AP table, routing and timing mutants against the independent AP equivalents."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

h = "fury/rotation/hybrid/horizon"
d = h + "/slayer/dynamic"
p = d + ".rs"
m.SUITES["blood_fury"] = (
    ("fury::rotation::hybrid::horizon::slayer::dynamic::blood_fury::",),
    [
        (
            "static_attacks",
            "fury/rotation.rs",
            "full_plate, stacks, boosted)?",
            "full_plate, stacks, false)?",
        ),
        ("static_slayer", h + "/slayer.rs", "mode == TableMode::BloodFury,", "false,"),
        (
            "static_white",
            p,
            "damage: compile(&powered, true)?",
            "damage: compile(&powered, false)?",
        ),
        (
            "white_route",
            p,
            "let damage = self.damage(x);",
            "let damage = &self.damage;",
        ),
        ("terms_route", p, "&self.slayer_at(x).ok_or", "&self.slayer.ok_or"),
        (
            "snapshot_route",
            p,
            "&self.law.damage(x).snapshots",
            "&self.law.damage.snapshots",
        ),
        (
            "phase_route",
            p,
            ".and_then(|v| v.active_power(x))",
            ".and_then(|v| v.active_power(&Point::default()))",
        ),
        (
            "first_tick",
            p,
            "x.racial.live(self.racial) > 0",
            "x.racial.live(self.racial) > 1",
        ),
        ("infinite", p, "x.racial.live(self.racial) > 0", "true"),
        ("rend_expiry", d + "/step/interval.rs", "self.slayer_at(x),", "self.slayer,"),
        (
            "orc_needs_reck",
            d + "/racial.rs",
            "action == RacialAction::Berserking && x.reck == 0",
            "action != RacialAction::None && x.reck == 0",
        ),
        (
            "short_window",
            "fury/racial.rs",
            "Self::BloodFury => 15_000",
            "Self::BloodFury => 14_000",
        ),
        (
            "wrong_cd",
            "fury/racial.rs",
            "Self::BloodFury => 120_000",
            "Self::BloodFury => 121_000",
        ),
    ],
)
if __name__ == "__main__":
    for _, file, old, new in m.SUITES["blood_fury"][1]:
        m.replace(Path(file).read_text(), old, new)
    # Parallel release builds on the same host may delay a clean compilation.
    from functools import partial

    m.cargo_test = partial(m.cargo_test, timeout=600)
    raise SystemExit(m.main())
