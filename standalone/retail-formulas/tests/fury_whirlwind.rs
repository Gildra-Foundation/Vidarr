use retail_formulas::{
    critical::CriticalDamage,
    fury::{
        equipped::Precombat,
        whirlwind::{Whirlwind, WhirlwindState},
        Fury,
    },
    Error,
};

const WEAPONS: [f64; 2] = [100.16, 50.07];

fn stats() -> Precombat {
    Precombat {
        strength: 1000.,
        armor: 0.,
        attack_power: 1000.,
        crit: 0.25,
        attack_haste: 1.,
        mastery_points: 10.,
        mastery: 0.14,
        magical_affinity: false,
        damage_versatility: 0.08,
    }
}

fn cast(entries: &[(u32, u8)], state: WhirlwindState) -> Whirlwind {
    Fury::new(entries)
        .unwrap()
        .whirlwind(&stats(), WEAPONS, CriticalDamage::default(), state)
        .unwrap()
}

fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-10, "{a} vs {b}");
}

#[test]
fn three_pairs_use_their_own_weapon_and_one_rage_grant() {
    // Independent expansion of AP and the two crit outcomes.
    let m = 0.503989 * 1.22 * 1.08 * (0.75 + 0.25 * 2.);
    let w = cast(&[], WhirlwindState::default());
    for pair in w.damage.chunks_exact(2) {
        close(pair[0], 1600. * m);
        close(pair[1], 1300. * 0.5 * m);
    }
    close(w.expected_damage(), 3. * (1600. + 650.) * m);
    assert_eq!(w.rage.points(), 3.);
    assert_eq!((w.cleave_stacks, w.cleave_ms), (0, 0));
    assert!(!w.applies_rend);
}

#[test]
fn improved_and_storm_of_blood_grant_separate_effects() {
    let default = WhirlwindState::default();
    let plain = cast(&[], default);
    let cleave = cast(&[(112298, 1)], default);
    let bleed = cast(&[(137472, 1)], default);
    assert_eq!(plain.damage, cleave.damage);
    assert_eq!(plain.damage, bleed.damage);
    assert_eq!(cleave.rage.points(), 4.);
    assert_eq!((cleave.cleave_stacks, cleave.cleave_ms), (4, 20000));
    assert!(!cleave.applies_rend);
    assert!(bleed.applies_rend);
    assert_eq!(bleed.rage.points(), 3.);
    assert_eq!(bleed.cleave_stacks, 0);
}

#[test]
fn one_target_selects_carving_blades_and_enrage_controls_mastery() {
    let inactive = WhirlwindState::default();
    let active = WhirlwindState {
        enraged: true,
        ..inactive
    };
    let base = cast(&[], inactive);
    let meat = cast(&[(136452, 1), (119112, 1)], inactive);
    let carving = cast(&[(137487, 1), (112267, 1)], active);
    let powerful = cast(&[(119112, 1)], active);
    assert_eq!(base.damage, meat.damage);
    for i in 0..6 {
        close(carving.damage[i] / base.damage[i], 1.50 * 1.14);
        close(powerful.damage[i] / base.damage[i], 1. + 25. * 0.014);
    }
}

#[test]
fn barbaric_training_only_modifies_critical_bonus_once() {
    let state = WhirlwindState {
        recklessness: true,
        avatar: true,
        overwhelmed: 3,
        ..Default::default()
    };
    let f = Fury::new(&[
        (112209, 1),
        (112240, 2),
        (112281, 1),
        (112285, 1),
        (112298, 1),
        (117411, 1),
    ])
    .unwrap();
    let w = f
        .whirlwind(&stats(), WEAPONS, CriticalDamage::mountain(), state)
        .unwrap();
    let raw = 3. * (1600. + 650.) * 0.503989 * 1.22 * 1.08 * 1.10 * 1.06 * 1.20 * 1.03;
    let crit = 1. + (2. * 1.02 - 1.) * 1.05;
    close(w.expected_damage(), raw * (0.55 + 0.45 * crit));
    assert_eq!(w.rage.points(), 6.);
    let capped = f
        .whirlwind(
            &Precombat {
                crit: 0.98,
                ..stats()
            },
            WEAPONS,
            CriticalDamage::mountain(),
            state,
        )
        .unwrap();
    close(capped.expected_damage(), raw * crit);
}

#[test]
fn empty_off_hand_removes_its_hits_and_dual_wield_bonus() {
    let f = Fury::new(&[(112240, 2), (134033, 1)]).unwrap();
    let w = f
        .whirlwind(
            &Precombat {
                attack_power: 1030.,
                ..stats()
            },
            [100.5, 0.],
            CriticalDamage::default(),
            Default::default(),
        )
        .unwrap();
    // round(1.03 * (1000 + trunc(6 * 100.5))) = 1651.
    let mh = 1651. * 0.503989 * 1.22 * 1.08 * 1.25;
    for pair in w.damage.chunks_exact(2) {
        close(pair[0], mh);
        assert_eq!(pair[1], 0.);
    }
    close(w.expected_damage(), 3. * mh);
}

#[test]
fn invalid_weapons_talents_and_overflow_are_rejected() {
    let check = |weapons, state| {
        Fury::new(&[])
            .unwrap()
            .whirlwind(&stats(), weapons, CriticalDamage::default(), state)
            .unwrap_err()
    };
    let default = WhirlwindState::default();
    assert_eq!(check([0., 50.], default), Error::Stats);
    assert_eq!(check([100., -0.5], default), Error::Stats);
    assert_eq!(check([100., f64::NAN], default), Error::Stats);
    assert_eq!(check([100., f64::MAX], default), Error::Overflow);
    assert_eq!(
        check(
            WEAPONS,
            WhirlwindState {
                avatar: true,
                ..default
            }
        ),
        Error::Entry
    );
    assert_eq!(
        check(
            WEAPONS,
            WhirlwindState {
                recklessness: true,
                ..default
            }
        ),
        Error::Entry
    );
    assert_eq!(
        check(
            WEAPONS,
            WhirlwindState {
                overwhelmed: 1,
                ..default
            }
        ),
        Error::Entry
    );
}
