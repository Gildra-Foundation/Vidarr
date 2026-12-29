use retail_formulas::{
    critical::CriticalDamage,
    fury::{
        equipped::Precombat,
        rampage::{Rampage, RampageState},
        Fury,
    },
    Error,
};

// Analytic controls only. The fractional DPS values exercise truncation
// independently of the AP coefficients and off-hand penalty.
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

fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-10, "{a} vs {b}");
}

fn cast(entries: &[(u32, u8)], state: RampageState) -> Rampage {
    Fury::new(entries)
        .unwrap()
        .rampage(&stats(), WEAPONS, CriticalDamage::default(), state)
        .unwrap()
}

#[test]
fn all_four_hits_already_benefit_from_enrage() {
    let cast = cast(&[(112277, 1)], RampageState::default());
    let expected = [
        1300. * 0.5 * 2.03065,
        1600. * 1.18455,
        1300. * 0.5 * 2.70756,
        1600. * 1.523,
    ]
    .map(|d| d * 1.22 * 1.14 * 1.08 * (0.75 + 0.25 * 2.));
    for (a, b) in cast.damage.into_iter().zip(expected) {
        close(a, b);
    }
    close(cast.expected_damage(), expected.iter().sum());
    assert_eq!((cast.cost, cast.enrage_ms), (80., 4000));
    assert_eq!(cast.outcomes().map(|o| o.probability), [1., 0., 0., 0.]);
}

#[test]
fn refund_and_two_shared_charge_resets_use_one_joint_law() {
    let talents = [(112277, 1), (112216, 1), (112276, 1)];
    let ready = cast(&talents, RampageState::default());
    let branches = ready.outcomes();
    assert_eq!((ready.hack_icd_ms, ready.hack_buff_ms), (500, 8000));
    close(ready.hack_multiplier, 1.2);
    assert_eq!(branches.map(|o| o.restored_charges), [0, 0, 2, 2]);
    assert_eq!(
        branches.map(|o| o.hack_and_slash),
        [false, false, true, true]
    );
    assert_eq!(branches.map(|o| o.refund), [0., 8., 0., 8.]);
    for (outcome, p) in branches.into_iter().zip([0.20, 0.05, 0.60, 0.15]) {
        close(outcome.probability, p);
    }
    close(branches.iter().map(|o| o.probability).sum(), 1.);
    close(
        branches
            .iter()
            .map(|o| o.probability * (ready.cost - o.refund))
            .sum(),
        78.4,
    );
    let blocked = cast(
        &talents,
        RampageState {
            hack_on_cooldown: true,
            ..Default::default()
        },
    );
    assert_eq!(
        blocked.outcomes().map(|o| o.probability),
        [0.8, 0.2, 0., 0.]
    );
}

#[test]
fn apex_berserk_adds_strength_after_the_first_hit_and_recklessness_scales_by_rank() {
    for (rank, cost, bonus) in [(1, 65., 1.05), (2, 50., 1.10)] {
        let talents = [
            (112277, 1),
            (112216, 1),
            (112281, 1),
            (137004, 1),
            (137003, rank),
        ];
        let state = RampageState {
            recklessness: true,
            berserk_stacks: 1,
            strength_before_floor: Some(1000.99),
            ..Default::default()
        };
        let r = cast(&talents, state);
        assert_eq!((r.cost, r.refund), (cost, cost * 0.1));
        let m = 1.22 * 1.14 * 1.08 * 1.45 * 1.10 * bonus;
        close(r.damage[0], 1331. * 0.5 * 2.03065 * m);
        close(r.damage[1], 1661. * 1.18455 * m);
        close(r.damage[2], 1361. * 0.5 * 2.70756 * m);
        close(r.damage[3], 1661. * 1.523 * m);
        let capped = cast(
            &talents,
            RampageState {
                berserk_stacks: 10,
                ..state
            },
        );
        close(capped.damage[0], 1601. * 0.5 * 2.03065 * m);
        close(capped.damage[1], 1901. * 1.18455 * m);
        let inactive = cast(
            &talents,
            RampageState {
                recklessness: false,
                ..state
            },
        );
        assert_eq!(inactive.cost, 80.);
        close(r.damage[1] / inactive.damage[1], bonus * 1.45 / 1.25);
    }
}

#[test]
fn class_and_hero_auras_apply_to_each_hand_only_when_eligible() {
    let base = cast(&[(112277, 1)], RampageState::default());
    let slayer = cast(
        &[
            (112277, 1),
            (117411, 1),
            (123409, 1),
            (136453, 1),
            (112285, 1),
            (112240, 2),
        ],
        RampageState {
            avatar: true,
            brutal_finish: true,
            executioners_wrath: true,
            overwhelmed: 3,
            ..Default::default()
        },
    );
    let thane = cast(
        &[(112277, 1), (117405, 1), (119112, 1)],
        RampageState::default(),
    );
    for i in 0..4 {
        close(
            slayer.damage[i] / base.damage[i],
            1.20 * 1.50 * 1.10 * 1.03 * 1.06,
        );
        close(
            thane.damage[i] / base.damage[i],
            1.25 * (1. + 25. * 0.014) / 1.14,
        );
    }
}

#[test]
fn crit_caps_and_attack_power_bonus_includes_weapon() {
    let result = Fury::new(&[(112277, 1), (112281, 1), (134033, 1)])
        .unwrap()
        .rampage(
            &Precombat {
                crit: 0.95,
                attack_power: 1030.,
                ..stats()
            },
            [100.5, 50.07],
            CriticalDamage::mountain(),
            RampageState {
                recklessness: true,
                ..Default::default()
            },
        )
        .unwrap();
    // round((1000 + trunc(6 * 100.5)) * 1.03) = 1651
    close(
        result.damage[1],
        1651. * 1.18455 * 1.22 * 1.14 * 1.08 * 2.04,
    );
}

#[test]
fn missing_weapons_invalid_state_and_overflow_fail_closed() {
    let cast = |entries: &[(u32, u8)], weapons, state| {
        Fury::new(entries)
            .unwrap()
            .rampage(&stats(), weapons, CriticalDamage::default(), state)
            .unwrap_err()
    };
    let default = RampageState::default();
    let talents = [(112277, 1)];
    assert_eq!(cast(&[], WEAPONS, default), Error::Entry);
    assert_eq!(cast(&talents, [0., 50.], default), Error::Stats);
    assert_eq!(cast(&talents, [100., f64::NAN], default), Error::Stats);
    assert_eq!(cast(&talents, [100., f64::MAX], default), Error::Overflow);
    assert_eq!(
        cast(
            &talents,
            WEAPONS,
            RampageState {
                avatar: true,
                ..default
            }
        ),
        Error::Entry
    );
    assert_eq!(
        cast(&[(112277, 1), (137004, 1)], WEAPONS, default),
        Error::Stats
    );
    assert_eq!(
        cast(
            &[(112277, 1), (117411, 1)],
            WEAPONS,
            RampageState {
                overwhelmed: 6,
                ..default
            }
        ),
        Error::Stats
    );
}
