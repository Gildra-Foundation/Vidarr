from mutate import mutate

mutate(
    "intake",
    ["snapshot", "catalog", "dbc", "levels", "intake"],
    [
        ("socket", "socket != 0", "false"),
        ("limit", "rule.limited ||", "false ||"),
        ("set", "rule.set ||", "false ||"),
        ("effect", "gear != Equipment::default()", "false"),
        ("stamina", "i != 2", "i != 3"),
        ("crit", "[0, 36, 27, 28, 29, 30]", "[0, 36, 28, 27, 29, 30]"),
        ("weapon", "w.combat_dps", "w.tooltip_dps"),
        ("stock", "a.quantity != 1", "a.quantity == 0"),
        ("price", "price: a.buyout.expect", "price: 1 + a.buyout.expect"),
        ("slot", "1 << i", "1 << (i % 15)"),
    ],
    2,
    "raw_intake",
)
