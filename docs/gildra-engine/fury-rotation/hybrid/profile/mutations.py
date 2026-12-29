"""Use PYTHONPATH=. and run from standalone/retail-formulas."""

import mutate_fury as m

SRC = "fury/profile.rs"
CHANGES = [
    (
        "duplicate",
        "if fields.insert(key, value).is_some()",
        "if fields.insert(key, value).is_some() && false",
    ),
    ("unknown", "issues.extend(fields.keys()", "issues.extend(fields.keys().take(0)"),
    ("optional_slot", "check(key, value, true)", "check(key, value, false)"),
    ("partial_variant", "value != expected", "!value.starts_with(expected)"),
    (
        "wrong_hand",
        "[&elkardia::MAIN, &elkardia::OFF]",
        "[&elkardia::OFF, &elkardia::MAIN]",
    ),
    ("lost_rank", "(t.entry, choice.rank())", "(t.entry, 1)"),
    (
        "hide_omnium",
        "omnium,\n                });",
        "omnium: vec![],\n                });",
    ),
    (
        "rune_not_checked",
        "crate::select(72, &entries)?;",
        "let _ = crate::select(72, &entries);",
    ),
    ("optional_role", 'check("role", "attack", false)', 'check("role", "tank", false)'),
]
m.SUITES["profile"] = (
    ("fury::profile::tests::",),
    [(name, SRC, before, after) for name, before, after in CHANGES],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
