"""Profile and eligibility changes compiled in isolated Cargo copies."""

from mutate import mutate

mutate(
    "catalog",
    ["snapshot", "catalog"],
    [
        (
            "race_from_actor",
            '("dwarf", 90) => Ok(Self::Dwarf90)',
            '("dwarf", 90) => Ok(Self::Pandaren90)',
        ),
        (
            "wrong_player_level",
            "Self::Pandaren90 | Self::Dwarf90 => 90",
            "Self::Pandaren90 | Self::Dwarf90 => 81",
        ),
        (
            "wrong_profile_order",
            "[Self::BloodElf81, Self::Pandaren90, Self::Dwarf90]",
            "[Self::BloodElf81, Self::Dwarf90, Self::Pandaren90]",
        ),
        ("wrong_index", "self as usize", "0"),
        ("elf_side", "check(10., 1.,", "check(10., 2.,"),
        ("dwarf_side", "check(3., 2.,", "check(3., 1.,"),
        ("dwarf_race", "check(3., 2.,", "check(4., 2.,"),
        ("pandaren_side", "check(id, 0.,", "check(id, 1.,"),
        ("pandaren_neutral", "[24., 25., 26.]", "[25., 26.]"),
        ("pandaren_alliance", "[24., 25., 26.]", "[24., 26.]"),
        ("pandaren_horde", "[24., 25., 26.]", "[24., 25.]"),
        ("ignore_faction", "args[13] as u32 & 3 == 0", "true"),
        ("omit_race", 'fields[1] == "-1" && fields[2] == "-1"', "true"),
        ("faction_error", '5 => "faction"', '5 => "race"'),
        ("coalesce", "elf == panda && elf == dwarf", "elf == panda"),
        ("swap_decisions", "[elf, panda, dwarf]", "[elf, dwarf, panda]"),
        ("force_first", "rules[wearer.index()]", "rules[0]"),
    ],
    3,
    "account_for_every_realm",
)
