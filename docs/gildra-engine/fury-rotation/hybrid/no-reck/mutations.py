"""Paired white-attack, buff and trigger mutations, built in a private crate."""

import mutate_fury as m

DYNAMIC = "fury/rotation/hybrid/horizon/slayer/dynamic.rs"
BERSERK = "fury/rotation/storm/berserk.rs"
ROTATION = "fury/rotation.rs"
HYBRID = "fury/rotation/hybrid.rs"
AURAS = "fury/rotation/hybrid/horizon/slayer/dynamic/auras.rs"

m.SUITES["passive"] = (
    ("fury::rotation::hybrid::horizon::slayer::dynamic::tests::passive_berserk_",),
    [
        ("guard_abandon", HYBRID, "134032 | 119139 => variable", "134032 => variable"),
        ("guard_anger", HYBRID, "134032 | 119139 => variable", "119139 => variable"),
        (
            "guard_stacks",
            HYBRID,
            "variable && self.berserker_rank().is_ok()",
            "variable && self.entry(112281).is_some() && self.berserker_rank().is_ok()",
        ),
        (
            "bleed_without_cast",
            ROTATION,
            "let bleed = if self.entry(119139).is_some() && self.entry(112281).is_some()",
            "let bleed = if self.entry(119139).is_some()",
        ),
        (
            "wrong_stride",
            DYNAMIC,
            "self.white_modes * usize::from(x.auras.berserk())",
            "2 * usize::from(x.auras.berserk())",
        ),
        (
            "zero_stack_white",
            DYNAMIC,
            "self.white_modes * usize::from(x.auras.berserk())",
            "0 * usize::from(x.auras.berserk())",
        ),
        (
            "ignore_avatar",
            BERSERK,
            "(true, None) => Phases::new(down, prepare(false, true, k)?, proc_ms, 0)?",
            "(true, None) => Phases::without_avatar(down, None)?",
        ),
        (
            "force_cast",
            BERSERK,
            "(false, None) => Phases::without_avatar(down, None)?",
            "(false, None) => return Err(Error::Entry.into())",
        ),
        ("manual", AURAS, "let mut manual = 0;", "let mut manual = 3;"),
        (
            "rampage",
            AURAS,
            "self.request(rules, 1, rules.lag)",
            "self.request(rules, 0, rules.lag)",
        ),
    ],
)


def replace_production(source, old, new):
    # Inline cfg(test) helper methods and external test modules can
    # precede the production implementation in these Rust files.
    prod, boundary, tests = source.partition("#[cfg(test)]\nmod tests {")
    if old == new or prod.count(old) != 1 or old in tests:
        raise ValueError(f"ambiguous production edit: {old}")
    return prod.replace(old, new) + boundary + tests


if __name__ == "__main__":
    m.replace = replace_production
    for _, path, old, new in m.SUITES["passive"][1]:
        replace_production((m.ROOT / path).read_text(), old, new)
    raise SystemExit(m.main())
