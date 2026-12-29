"""Use PYTHONPATH=. and run from standalone/retail-formulas."""

import mutate_fury as m

SRC = "selection/stream.rs"
CHANGES = [
    ("unstable", "*k <= tie", "*k < tie"),
    ("reverse_key", "*k <= tie", "*k >= tie"),
    (
        "signed_zero",
        "prev.priority == priority",
        "prev.priority.to_bits() == priority.to_bits()",
    ),
    ("local_index", "let index = offset + i;", "let index = i;"),
    ("accept_inf", "!score.is_finite()", "score.is_nan()"),
    ("overread", ".take(WINDOW)", ".take(WINDOW * 2)"),
]
m.SUITES["stream"] = (
    ("selection::stream::tests::",),
    [(name, SRC, before, after) for name, before, after in CHANGES],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
