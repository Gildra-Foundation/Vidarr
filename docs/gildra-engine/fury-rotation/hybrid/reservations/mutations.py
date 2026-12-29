"""Compile isolated production edits. Run from standalone/retail-market with PYTHONPATH=."""

from mutate import mutate

mutate(
    "reservations",
    ["snapshot", "catalog", "dbc", "levels", "intake", "prepared", "reservations"],
    [
        ("workers", "workers > MAX_WORKERS", "workers > MAX_WORKERS + 1"),
        ("zero_profile", "profiles == 0", "false"),
        ("price", "copper > MAX_COPPER", "copper >= MAX_COPPER"),
        ("tables", "48 * MIB", "40 * MIB"),
        ("profiles", "(profiles, PROFILE)", "(1, PROFILE)"),
        ("queue", "(jobs.len(), OUTPUT)", "(1, OUTPUT)"),
        ("new_capture", "if captures.insert(name)", "if !captures.insert(name)"),
        (
            "ignore_limit",
            "markets.insert((name, realm, copper))",
            "markets.insert((name, realm, 0u64))",
        ),
        ("offers", "offers * size_of::<Offer<6>>()", "offers * 8"),
        ("retained", ".checked_add(prepared_bytes)", ".checked_add(0)"),
        ("input", "raw.next_power_of_two()", "raw"),
        ("floor", "SCRATCH.max(intake)", "intake"),
        ("control", "sums * CONTROL_ROW", "0"),
        ("overflow", ".checked_mul(bytes)", ".checked_mul(0)"),
        ("bounds", "(offers, sums))", "(sums, offers))"),
    ],
    4,
    "raw_caps",
)
