"""Use PYTHONPATH=. and run from standalone/retail-formulas."""

import mutate_fury as m

SRC = "fury/rotation/hybrid/gear.rs"
CHANGES = [
    (
        "reverse_leader",
        "self.pick == Some(self.ranking[0].standing.index)",
        "self.pick != Some(self.ranking[0].standing.index)",
    ),
    ("ignore_pair", "self.needs_refinement()", "false"),
    ("always_pair", "self.needs_refinement()", "true"),
    (
        "ignore_close",
        "} else {\n            self.is_close()",
        "} else {\n            false",
    ),
    (
        "always_confirm",
        "} else {\n            self.is_close()",
        "} else {\n            true",
    ),
]
m.SUITES["combined"] = (
    ("fury::rotation::hybrid::gear::tests::paired_refinement",),
    [(name, SRC, old, new) for name, old, new in CHANGES],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
