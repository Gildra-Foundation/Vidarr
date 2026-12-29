"""Directed production edits, executed from standalone/retail-market."""

import sys

from mutate import mutate

cases = {
    "snapshot": (
        ["snapshot"],
        [
            ("manifest", "4 << 10", "8 << 10"),
            ("packed", "PACKED_LIMIT: u64 = 2", "PACKED_LIMIT: u64 = 4"),
            ("packed_guard", "packed.limit() == 0", "false"),
            ("decoded", "12 << 20", "64 << 20"),
            ("overread", "reader.take(limit + 1)", "reader.take(limit + 2)"),
            ("truncate", "reader.take(limit + 1)", "reader.take(limit)"),
            ("exact", "as u64 > limit", "as u64 >= limit"),
            ("capacity", "end.next_power_of_two()", "2 * end.next_power_of_two()"),
            ("interrupt", "=> continue,", "=> return Ok(bytes),"),
        ],
        2,
        "replay_every_pinned_realm",
    ),
    "catalog": (
        ["snapshot", "catalog"],
        [
            ("packed", "128 << 10", "16 << 20"),
            ("digest", 'format!("{:x}", Sha256::digest(&bytes)) != pin', "false"),
            ("decoded", "2 << 20", "16 << 20"),
        ],
        3,
        "account_for_every_realm",
    ),
}
module = sys.argv[1]
mutate(module, *cases[module])
