use super::*;

fn owned() -> Equipment {
    Equipment {
        strength: 277,
        armor: 404,
        full_plate: true,
        ratings: [327, 208, 236, 31],
        hands: [
            Hand {
                min: 54.,
                max: 102.,
                dps: 21.814189910888672,
                speed_ms: 3600,
            },
            Hand {
                min: 52.,
                max: 87.,
                dps: 19.32564926147461,
                speed_ms: 3600,
            },
        ],
    }
}

#[test]
fn blood_elf_plate_and_talent_import() {
    for profile in [
        ARCHIVE.replace("level=81", "level=90"),
        ARCHIVE.replace("race=blood_elf", "race=human"),
        ARCHIVE.replace("spec=fury", "spec=arms"),
        format!("{ARCHIVE}\nclass_talents=foo"),
        format!("{ARCHIVE}\nlevel=81"),
    ] {
        assert!(Thane::from_profile(&profile).is_err());
    }
    let actor = Thane::from_profile(ARCHIVE).unwrap();
    let bare = actor.prepare(owned(), Buffs::default()).unwrap();
    assert_eq!(bare.displayed_ap, 540.);
    assert!((bare.armor - 488.84).abs() < 1e-10);
    assert!((bare.combat.crit - 0.3207238232326509).abs() < 1e-12);
    assert_eq!(bare.combat.armor_reduction, 525. / 1496.);
    assert!(
        actor
            .prepare(
                Equipment {
                    full_plate: false,
                    ..owned()
                },
                Buffs::default()
            )
            .unwrap()
            .displayed_ap
            < 540.
    );
}

#[test]
fn snapshot_and_offhand_dps_are_independent_of_white_weapon_rolls() {
    let actor = Thane::from_profile(ARCHIVE).unwrap();
    let full = actor.prepare(owned(), Buffs::FULL).unwrap();
    assert_eq!(full.ratings, [359., 240., 401., 31.]);
    assert_eq!(
        (full.displayed_ap, full.combat.main_ap, full.combat.off_ap),
        (630., 767., 751.)
    );
    assert_eq!(full.weapons.map(|w| w.average), [78., 69.5]);
    assert!((full.mastery_bonus - 0.5532793711400923).abs() < 1e-12);
    let mut reversed = owned();
    reversed.hands.reverse();
    let active = actor
        .prepare(
            reversed,
            Buffs {
                potion: true,
                ..Buffs::FULL
            },
        )
        .unwrap();
    assert_eq!(
        (active.combat.main_ap, active.combat.off_ap),
        (1517., 1533.)
    );
    reversed.hands[1].dps = f64::NAN;
    assert!(actor.prepare(reversed, Buffs::FULL).is_err());
}

#[test]
fn level_81_diminishing_returns_and_partial_oil() {
    let actor = Thane::from_profile(ARCHIVE).unwrap();
    let boost = actor
        .prepare(
            Equipment {
                ratings: [600, 300, 680, 850],
                ..owned()
            },
            Buffs {
                oils: [true, false],
                ..Buffs::default()
            },
        )
        .unwrap();
    assert_eq!(boost.ratings, [616., 316., 680., 850.]);
    assert!(
        (boost.combat.crit - (0.08 + (39. + 0.8 * (616. / RATING.crit - 40.)) / 100.)).abs()
            < 1e-12
    );
}
