//! Public boundary tests. Item values come only from the verifying callback.
use super::*;
use crate::{
    fury::{
        plate,
        tree::{ELKARDIA, MID},
    },
    selection::pairs::Offer,
};
use std::fmt::Write;

const OPTIONAL: [&str; 6] = ["neck", "back", "finger1", "finger2", "trinket1", "trinket2"];

fn source(race: &str, level: u8, mask: u32) -> String {
    let talents = if level == 81 { ELKARDIA } else { MID };
    let race = match race {
        "night_elf_day" => "night_elf\ntime_of_day=day",
        "night_elf_night" => "night_elf\ntime_of_day=night",
        other => other,
    };
    let mut source =
        format!("warrior=\"Иней\"\nlevel={level}\nrace={race}\nspec=fury\ntalents={talents}\n");
    for (i, key) in SLOT_NAMES.iter().enumerate().rev() {
        let missing = OPTIONAL
            .iter()
            .position(|k| k == key)
            .is_some_and(|j| mask & (1 << j) == 0);
        let value = if missing {
            "empty".to_string()
        } else {
            format!("item-{i}")
        };
        writeln!(source, "{key}={value}").unwrap();
    }
    source
}

fn columns(i: usize) -> [u32; 6] {
    std::array::from_fn(|j| (1 + i + 19 * j) as u32)
}

fn piece(slot: &str, value: &str) -> Option<Piece> {
    let i = value.strip_prefix("item-")?.parse::<usize>().ok()?;
    assert_eq!(SLOT_NAMES[i], slot);
    Some(Piece {
        stats: columns(i),
        weapon: (i >= 14).then(|| Weapon {
            min: 20. + i as f64,
            max: 60. + i as f64,
            speed: if i == 14 { 3.6 } else { 2.6 },
            dps: 20. + i as f64,
        }),
    })
}

#[test]
fn independent_names_do_not_select_or_override_a_control() {
    let normal = source("human", 81, 0);
    for name in ["Fresh", "\"Mixed Name\"", "Заря"] {
        let text = normal.replace("\"Иней\"", name);
        assert!(Control::identify(&text).is_none());
        assert!(ProfileInput::parse_independent(&text).is_ok());
    }
    for bad in [
        "Fury81",
        "\"MID1_Warrior_Fury\"",
        "MID2_Warrior_Fury",
        "\"\"",
        "\" \"",
        "\"a\"b\"",
        "foo=99",
        "ab\tcd",
        "\" Иней\"",
    ] {
        let text = normal.replace("\"Иней\"", bad);
        assert_eq!(
            ProfileInput::parse_independent(&text).err().unwrap(),
            [Issue::Mismatch("warrior")]
        );
    }
    let hero = include_str!("../../../fury-poc/hero.simc");
    assert!(ProfileInput::parse_independent(hero).is_err());
    let renamed = hero.replace("Fury81", "Other");
    assert!(Control::Elkardia.prepare_profile(&renamed).is_err());
    let parsed = ProfileInput::parse_independent(&renamed).unwrap();
    assert_eq!(parsed.changes().len(), 16);
    assert_eq!(
        parsed.resolve(|_, _| None).err(),
        Some(Issue::Mismatch("head"))
    );
}

#[test]
fn independent_headers_slots_and_talent_exclusions_are_mandatory() {
    let normal = source("blood_elf", 81, 63);
    for line in normal.lines() {
        let (key, _) = line.split_once('=').unwrap();
        let missing = ProfileInput::parse_independent(&normal.replace(line, ""))
            .err()
            .unwrap();
        assert!(matches!(missing.as_slice(), [Issue::Missing(name)] if *name==key));
        let duplicate = ProfileInput::parse_independent(&format!("{normal}{line}"))
            .err()
            .unwrap();
        assert_eq!(duplicate, [Issue::Duplicate(key.into())]);
    }
    for bad in [
        normal.replace("blood_elf", "mag_har_orc"),
        normal.replace("blood_elf", "darkiron_dwarf"),
        normal.replace("blood_elf", "zandalari_troll"),
        normal.replace("blood_elf", "Dwarf"),
        normal.replace("level=81", "level=83"),
        normal.replace("level=81", "level=081"),
        normal.replace("spec=fury", "spec=arms"),
        normal.replace(ELKARDIA, MID),
        normal.replace(ELKARDIA, "bad-talent"),
        format!("{normal}omnium_talents=136822/136822"),
        format!("{normal}omnium_talents=112281"),
        format!("{normal}role=tank"),
        format!("{normal}position=front"),
        format!("{normal}source=combat"),
        format!("{normal}dps=5000"),
        format!("{normal}actions+=attack"),
        format!("{normal}gear_strength=7"),
        format!("{normal}empty"),
    ] {
        assert!(ProfileInput::parse_independent(&bad).is_err(), "{bad}");
    }
    for (i, key) in SLOT_NAMES.iter().enumerate() {
        let text = normal.replace(&format!("{key}=item-{i}\n"), &format!("{key}=empty\n"));
        assert_eq!(
            ProfileInput::parse_independent(&text).is_ok(),
            OPTIONAL.contains(key),
            "{key}"
        );
    }
    let with_runes = format!(
        "{normal}role=attack\nposition=back\nsource=default\nomnium_talents=136822/136823:1"
    );
    let input = ProfileInput::parse_independent(&with_runes).unwrap();
    assert_eq!(input.excluded_omnium(), [(136822, 1), (136823, 1)]);
    let actor = input.resolve(piece).unwrap();
    assert_eq!(actor.excluded_omnium(), [(136822, 1), (136823, 1)]);
    assert!(matches!(
        plate::exhaustive(&actor, Default::default(), 0, 1),
        Err(plate::Error::UnsupportedProfile)
    ));
}

#[test]
fn haranir_requires_the_default_humanoid_target() {
    for (race, id) in [("haranir_horde", 20), ("haranir_alliance", 21)] {
        assert_eq!(race_id(race), Some(id));
        let input = source(race, 90, 63);
        for key in ["target_race", "target_type", "enemy", "creature_type"] {
            let text = format!("{input}{key}=beast");
            let errors = ProfileInput::parse_independent(&text).err().unwrap();
            assert_eq!(errors, [Issue::Unsupported(key.into())]);
        }
    }
}

#[test]
fn verify_every_equipped_piece_and_weapon_before_scoring() {
    let input = source("goblin", 90, 63);
    let parse = || ProfileInput::parse_independent(&input).unwrap();
    for key in SLOT_NAMES {
        let absent = parse().resolve(|k, v| if k == key { None } else { piece(k, v) });
        assert_eq!(absent.err(), Some(Issue::Mismatch(key)));
        let wrong = parse().resolve(|k, v| {
            let mut item = piece(k, v)?;
            if k == key {
                item.weapon = if item.weapon.is_none() {
                    piece("main_hand", "item-14")?.weapon
                } else {
                    None
                };
            }
            Some(item)
        });
        assert_eq!(wrong.err(), Some(Issue::Mismatch(key)));
    }
    for key in ["main_hand", "off_hand"] {
        for field in 0..4 {
            let bad = parse().resolve(|k, v| {
                let mut item = piece(k, v)?;
                if k == key {
                    let hand = item.weapon.as_mut()?;
                    match field {
                        0 => hand.min = hand.max + 1.,
                        1 => hand.max = f64::INFINITY,
                        2 => hand.speed = 0.,
                        _ => hand.dps = f64::NAN,
                    }
                }
                Some(item)
            });
            assert!(matches!(bad, Err(Issue::Mechanics(_))));
        }
    }
}

#[test]
fn every_race_level_and_optional_slot_subset_reconstructs_exactly() {
    assert_eq!(
        RACES.map(|pair| pair.1),
        [1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 12, 14, 16, 17, 20, 21, 22, 24, 25, 26, 27, 28, 32]
    );
    assert_eq!(race_id("dark_iron_dwarf"), Some(12));
    assert_eq!(race_id("maghar_orc"), Some(14));
    assert_eq!(race_id("zandalari_troll"), None);
    for (race, id) in RACES
        .into_iter()
        .filter(|(r, _)| *r != "night_elf")
        .chain([("night_elf_day", 4), ("night_elf_night", 4)])
    {
        for level in [81, 90] {
            for mask in 0u32..64 {
                let text = source(race, level, mask);
                let input = ProfileInput::parse_independent(&text).unwrap();
                assert_eq!(input.identity(), (race, level));
                assert_eq!(input.changes().len(), 10 + mask.count_ones() as usize);
                let actor = input.resolve(piece).unwrap();
                let c = actor.candidate();
                assert_eq!(c.build.race_id(race), Ok(id));
                assert_eq!(race_id(race), Some(id));
                assert_eq!((c.race, c.build.level(), c.full_plate), (race, level, true));
                assert_eq!(
                    actor.branch(),
                    if level == 81 {
                        Branch::Thane
                    } else {
                        Branch::Slayer
                    }
                );
                assert_eq!(
                    c.weapons.map(|w| (w.min, w.max, w.speed, w.dps)),
                    [(34., 74., 3.6, 34.), (35., 75., 2.6, 35.)]
                );
                let mut total = [0; 6];
                for (i, slot) in SLOT_NAMES.iter().enumerate() {
                    let supplied = !text.lines().any(|line| line == format!("{slot}=empty"));
                    assert_eq!(actor.plain_slot(slot), supplied.then(|| columns(i)));
                    if supplied {
                        for (dst, add) in total.iter_mut().zip(columns(i)) {
                            *dst += add;
                        }
                    }
                }
                let s = c.items[0];
                assert_eq!(c.items.len(), 1);
                assert_eq!(s.bonus_armor, 0.);
                let [crit, haste, mastery, vers] = s.ratings;
                assert_eq!(
                    [s.strength, s.armor, crit, haste, mastery, vers],
                    total.map(f64::from)
                );
            }
        }
    }
}

#[test]
fn head_and_chest_purchases_remove_only_the_resolved_copies() {
    let actor = ProfileInput::parse_independent(&source("tauren", 90, 0))
        .unwrap()
        .resolve(piece)
        .unwrap();
    let offers = [
        vec![Offer {
            lot: 77,
            price: 22,
            stats: [15, 1, 6, 2, 9, 7],
        }],
        vec![Offer {
            lot: 92,
            price: 25,
            stats: [62, 3, 5, 7, 9, 4],
        }],
    ];
    let market = plate::exhaustive(&actor, offers.clone(), 47, 1).unwrap();
    assert_eq!(market.unique, 4);
    for (i, c) in market.candidates().into_iter().enumerate() {
        let mut expected = actor.candidate().items[0];
        let cart = market.cart(i);
        for (j, slot) in ["head", "chest"].into_iter().enumerate() {
            if cart.lots[j] != 0 {
                let old = actor.plain_slot(slot).unwrap();
                let new = offers[j][0].stats;
                let diff = |k: usize| f64::from(new[k]) - f64::from(old[k]);
                expected.strength += diff(0);
                expected.armor += diff(1);
                for k in 0..4 {
                    expected.ratings[k] += diff(k + 2);
                }
            }
        }
        let s = c.items[0];
        assert_eq!(
            (s.strength, s.armor, s.ratings),
            (expected.strength, expected.armor, expected.ratings)
        );
        assert_eq!(c.weapons.map(|w| w.speed), [3.6, 2.6]);
    }
}

#[test]
fn explicit_time_is_mandatory_only_for_night_elves() {
    for level in [81, 90] {
        let night_elf = source("night_elf", level, 63);
        let parse = |text: &str| ProfileInput::parse_independent(text).map(|p| p.identity());
        assert_eq!(parse(&night_elf), Err(vec![Issue::Missing("time_of_day")]));
        for term in ["day", "night"] {
            let mode = format!("night_elf_{term}");
            let key = format!("time_of_day={term}");
            let profile = format!("{night_elf}{key}\n");
            let (race, _) = parse(&profile).unwrap();
            assert_eq!(race, mode);
            assert_eq!(equipment_race(race), "night_elf");
            assert!(parse(&night_elf.replace("night_elf", &mode)).is_err());
            assert!(parse(&format!("{profile}{key}\n")).is_err());
            assert!(parse(&profile.replace("night_elf", "blood_elf")).is_err());
            assert!(parse(&profile.replace("time_of_day", "timeofday")).is_err());
        }
        for bad in ["DAY", "dusk", "solar", "default", "1"] {
            assert_eq!(
                parse(&format!("{night_elf}time_of_day={bad}")),
                Err(vec![Issue::Mismatch("time_of_day")])
            );
        }
    }
}
