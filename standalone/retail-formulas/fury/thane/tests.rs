use super::*;

pub(in crate::fury) fn owned() -> Equipment {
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

#[test]
fn battle_requires_stationary_single_target_and_full_plate() {
    use retail_combat::{Encounter, Phase};
    let actor = Thane::from_profile(ARCHIVE).unwrap();
    assert!(actor
        .battle(Equipment {
            full_plate: false,
            ..owned()
        })
        .is_err());
    let battle = actor.battle(owned()).unwrap();
    let phase = Phase {
        duration: 120000,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    };
    for wrong in [
        Phase {
            duration: 60000,
            ..phase.clone()
        },
        Phase {
            moving: true,
            ..phase.clone()
        },
        Phase {
            enemies: vec![1, 2],
            ..phase.clone()
        },
    ] {
        assert_eq!(
            Encounter::new(vec![wrong])
                .unwrap()
                .dps(&mut battle.start(301901, 0, true)),
            Err(retail_combat::Error::Unsupported)
        );
    }
    let control = Encounter::new(vec![phase]).unwrap();
    let mut first = battle.start(301901, 0, true);
    let dps = control.dps(&mut first).unwrap();
    assert_eq!(
        dps,
        control.dps(&mut battle.start(301901, 0, false)).unwrap()
    );
    let actions = first.trace().unwrap();
    for (i, expected) in [
        "auto_attack",
        "charge",
        "recklessness",
        "potion",
        "rampage",
        "bloodbath",
    ]
    .iter()
    .enumerate()
    {
        assert_eq!(actions[i].action, *expected);
    }
    assert!(actions[5].ms.abs_diff(977) < 10);
    assert_eq!(actions[4].rage, actions[1].rage + 70.);
    assert!(actions.iter().all(|d| (0.0..=100.0).contains(&d.rage)));
}

#[test]
fn potion_precedes_first_rampage_child() {
    use retail_combat::{Encounter, Event, Ms, Phase, Sink};
    #[derive(Default)]
    struct FirstHit(f64);
    impl Sink for FirstHit {
        fn record(&mut self, ms: Ms, e: Event) {
            if ms == 0 && e.spell == 184707 {
                self.0 += e.amount;
            }
        }
    }
    let battle = Thane::from_profile(ARCHIVE)
        .unwrap()
        .battle(owned())
        .unwrap();
    let mut first = FirstHit::default();
    let control = Encounter::new(vec![Phase {
        duration: 120000,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    }])
    .unwrap();
    control
        .run(&mut battle.start(301901, 0, false), &mut first)
        .unwrap();
    // M70 logs 6029.162915 at AP 1517 before armor and the crit roll.
    let expected = 6029.162915 * (971. / 1496.) * (1. + 0.5442808946193324);
    assert!((first.0 - expected).abs() < 0.001, "{}", first.0);
}

#[test]
fn looming_darkness_is_opt_in_and_counts_only_active_time() {
    use retail_combat::{Encounter, Phase};
    let actor = Thane::from_profile(ARCHIVE).unwrap();
    let control = Encounter::new(vec![Phase {
        duration: 120000,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    }])
    .unwrap();
    let without = actor.battle(owned()).unwrap();
    let mut plain = without.start(301901, 0, false);
    control.dps(&mut plain).unwrap();
    assert_eq!(plain.darkness(), None);
    let battle = actor.battle_with_darkness(owned()).unwrap();
    let mut total = 0;
    for i in 0..64 {
        let mut unit = battle.start(301901, i, false);
        control.dps(&mut unit).unwrap();
        let (procs, ms) = unit.darkness().unwrap();
        assert!(ms <= 120000 && ms as u64 <= u64::from(procs) * 10000);
        total += procs;
    }
    // Two RPPM with bad luck protection on a 120s single-target fight.
    assert!((3 * 64..6 * 64).contains(&total));
}
