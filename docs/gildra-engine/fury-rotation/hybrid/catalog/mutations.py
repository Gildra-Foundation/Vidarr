from mutate import mutate

mutate(
    "catalog",
    ["snapshot", "catalog"],
    [
        ("slots", "0..16", "0..15"),
        ("spec", "1., 72., slot as f64", "1., 71., slot as f64"),
        ("inventory", "field(13)? != inv", "false"),
        ("skill", "field(3)?,", "0.,"),
        ("race", "10.,", "9.,"),
        ("limit", "limited: field(10)? != 0.", "limited: false"),
        ("set", "set: field(11)? != 0.", "set: false"),
        ("digest", 'format!("{:x}", Sha256::digest(&bytes)) != pin', "false"),
        ("realm", "self.sources != info.sources", "false"),
        ("budget", "price > budget", "price >= budget"),
    ],
    3,
    "account_for_every_realm",
)
