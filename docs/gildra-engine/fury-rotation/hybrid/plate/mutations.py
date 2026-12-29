"""From standalone/retail-formulas with PYTHONPATH set to the crate root."""

import mutate_fury as m

SRC = "fury/plate.rs"
CHANGES = [
    ("accept_zero_id", "offer.lot == 0 || ", ""),
    ("accept_free", "offer.price == 0 || ", ""),
    ("cross_slot_duplicate", "!seen.insert(offer.lot)", "!seen.insert((offer.lot, i))"),
    ("ignore_runes", "!actor.excluded_omnium().is_empty()", "false"),
    ("swap_equipped", "[0, 3]", "[3, 0]"),
    ("keep_chest", "!EQUIPPED.contains(&i)", "i != 0"),
    ("swap_ratings", "ratings: [c, h, m, v]", "ratings: [h, c, m, v]"),
    ("include_self", "group.cheapest < *cart", "group.cheapest <= *cart"),
    (
        "lose_multiplicity",
        "feasible += n;\n        unique",
        "feasible += 1;\n        unique",
    ),
    ("promote_baseline", "self.carts[1..]", "self.carts[..]"),
]
m.SUITES["plate"] = (
    ("fury::plate::tests::",),
    [(name, SRC, before, after) for name, before, after in CHANGES],
)
if __name__ == "__main__":
    raise SystemExit(m.main())
