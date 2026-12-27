use retail_formulas::{
    critical::CriticalDamage,
    fury::{
        equipped::Precombat,
        execute::{Execute, ExecuteState},
        rage::Rage,
        Fury,
    },
    Error,
};

// Off-hand AP is independent of main-hand AP. Both weapon terms truncate.
const WEAPONS: [f64; 2] = [100.16, 50.07];

fn stats() -> Precombat {
    Precombat {
        strength: 1000.,
        armor: 0.,
        attack_power: 1000.,
        crit: 0.25,
        attack_haste: 0.8,
        mastery_points: 10.,
        mastery: 0.14,
        damage_versatility: 0.08,
    }
}

fn fury(entries: &[u32]) -> Fury {
    Fury::new(&entries.iter().map(|&id| (id, 1)).collect::<Vec<_>>()).unwrap()
}

fn attack(entries: &[u32], state: ExecuteState) -> Execute {
    fury(entries)
        .execute(&stats(), WEAPONS, CriticalDamage::default(), state)
        .unwrap()
}

fn rage(amount: f64) -> Rage {
    Rage::from_points(amount).unwrap()
}

fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 1e-12 * b.abs().max(1.), "{a} vs {b}");
}

#[test]
fn hands_use_separate_weapon_power_and_only_the_off_hand_is_halved() {
    let cast = attack(&[], ExecuteState::default());
    let per_ap = 3.85268 * 1.22 * 1.08 * (0.75 + 0.25 * 2.);
    close(cast.damage[0], 1600. * per_ap);
    close(cast.damage[1], 1300. * per_ap * 0.5);
    close(cast.expected_damage(), 2250. * per_ap);
    let single = fury(&[112240])
        .execute(
            &stats(),
            [100.16, 0.],
            CriticalDamage::default(),
            ExecuteState::default(),
        )
        .unwrap();
    close(single.damage[0], cast.damage[0]);
    assert_eq!(single.damage[1], 0.);
}

#[test]
fn range_cost_and_massacre_threshold_include_boundary_values() {
    let cast = attack(&[], ExecuteState::default());
    assert_eq!(cast.cost(rage(19.95)), None);
    for (available, spent) in [(20., 20.), (26.35, 26.35), (40., 40.), (100., 40.)] {
        assert_eq!(cast.cost(rage(available)), Some(rage(spent)));
    }
    assert_eq!(cast.rage, rage(0.));
    assert_eq!((cast.base_cooldown_ms, cast.cooldown_ms), (6000, 4800));
    assert!(cast.target_ready(20.));
    assert!(!cast.target_ready(20.001));
    let massacre = attack(&[112279], ExecuteState::default());
    assert!(massacre.target_ready(35.));
    assert!(!massacre.target_ready(35.001));
    assert_eq!(
        (massacre.base_cooldown_ms, massacre.cooldown_ms),
        (4500, 3600)
    );
    assert_eq!(massacre.damage, cast.damage);
}

#[test]
fn improved_execute_and_wrath_change_the_resource_balance_independently() {
    let ordinary = attack(&[], ExecuteState::default());
    let improved = attack(&[112300], ExecuteState::default());
    let wrath = attack(&[136453], ExecuteState::default());
    assert_eq!(improved.damage, ordinary.damage);
    assert_eq!(wrath.damage, ordinary.damage);
    assert_eq!(improved.cost(rage(0.)), Some(rage(0.)));
    assert_eq!(improved.cost(rage(100.)), Some(rage(0.)));
    assert_eq!(improved.rage, rage(20.));
    assert_eq!(wrath.rage, rage(5.));
    assert_eq!(wrath.cost(rage(50.)), Some(rage(40.)));
    assert_eq!(wrath.executioners_wrath_ms, 4000);
    let combined = attack(
        &[112300, 136453, 112281, 136451],
        ExecuteState {
            recklessness: true,
            ..Default::default()
        },
    );
    assert_eq!(combined.rage, rage(37.5));
    assert_eq!(combined.cost(rage(0.)), Some(rage(0.)));
    assert!(combined.applies_deep_wounds);
    close(
        combined.expected_damage(),
        ordinary.expected_damage() * 1.45 / 1.25,
    );
}

#[test]
fn enrage_haste_mastery_and_thorim_are_independent() {
    let state = ExecuteState {
        enraged: true,
        ..Default::default()
    };
    let frenzied = attack(&[112267, 112279], state);
    let powerful = attack(&[119112, 112279, 118834], state);
    let base = attack(&[], ExecuteState::default()).expected_damage();
    close(frenzied.expected_damage(), base * 1.14);
    close(powerful.expected_damage(), base * 1.35 * 1.25);
    assert_eq!(frenzied.cooldown_ms, 3130);
    assert_eq!(powerful.cooldown_ms, 3600);
}

#[test]
fn executioner_and_show_no_mercy_use_the_existing_stacks_on_both_hands() {
    let state = ExecuteState {
        executioner: 3,
        overwhelmed: 2,
        ..Default::default()
    };
    let normal = attack(&[], ExecuteState::default());
    let stacks = attack(&[117411, 117398], state);
    let mercy = attack(&[117411, 117398, 117381], state);
    for i in 0..2 {
        // Only the second of the two Malice effects applies to Fury.
        close(stacks.damage[i], normal.damage[i] * 1.15 * 1.09 * 1.02);
        close(
            mercy.damage[i],
            stacks.damage[i] * (1. + 0.34 * 1.09) / 1.25,
        );
    }
    assert_eq!(mercy.overwhelmed_added, 0);
}

#[test]
fn ranked_crit_bonus_does_not_repeat_the_precombat_crit_chance() {
    let mut profile = stats();
    profile.crit = 0.95;
    profile.attack_power = 1030.;
    let talents = Fury::new(&[
        (112248, 2),
        (112240, 2),
        (112281, 1),
        (112285, 1),
        (134033, 1),
    ])
    .unwrap();
    let cast = talents
        .execute(
            &profile,
            WEAPONS,
            CriticalDamage::mountain(),
            ExecuteState {
                avatar: true,
                ..Default::default()
            },
        )
        .unwrap();
    let per_ap = 3.85268 * 1.22 * 1.08 * 1.06 * 1.20;
    close(cast.damage[0], 1648. * per_ap * (1. + 0.95 * 1.04 * 1.10));
    let capped = talents
        .execute(
            &profile,
            WEAPONS,
            CriticalDamage::mountain(),
            ExecuteState {
                recklessness: true,
                avatar: true,
                ..Default::default()
            },
        )
        .unwrap();
    close(capped.damage[1], 0.5 * 1339. * per_ap * (1. + 1.04 * 1.10));
}

#[test]
fn sudden_death_readiness_discount_and_cooldown_reset_are_distinct() {
    let stack = ExecuteState {
        sudden_death: 1,
        ..Default::default()
    };
    let death = attack(&[112301], stack);
    assert!(death.target_ready(100.));
    assert!(death.consumes_sudden_death);
    assert!(!death.resets_cooldown);
    assert_eq!(death.sudden_death_remaining, 0);
    assert_eq!(death.cost(rage(0.)), None);
    assert_eq!(death.dbc_cost(rage(0.)), Some(rage(0.)));
    assert_eq!(death.cost(rage(70.)), Some(rage(40.)));
    let improved = attack(&[112301, 112300], stack);
    assert_eq!(improved.cost(rage(0.)), improved.dbc_cost(rage(0.)));
    let fresh = attack(
        &[112301],
        ExecuteState {
            sudden_death_proc: true,
            ..Default::default()
        },
    );
    assert!(!fresh.target_ready(100.));
    assert!(fresh.resets_cooldown && fresh.consumes_sudden_death);
    assert_eq!(fresh.sudden_death_remaining, 0);
    assert_eq!(fresh.dbc_cost(rage(0.)), None);
}

#[test]
fn imminent_demise_and_onslaught_follow_the_stack_consumption() {
    let tal = [112301, 117411, 117385, 117406, 117417];
    let state = ExecuteState {
        executioner: 4,
        ..Default::default()
    };
    let regular = attack(&tal, state);
    assert!(!regular.triggers_imminent_demise);
    assert_eq!(regular.bladestorm_reduction_ms, 0);
    assert_eq!(regular.reap_chance_if_ready, 0.);
    let reset = attack(
        &tal,
        ExecuteState {
            sudden_death: 1,
            sudden_death_proc: true,
            imminent_demise_proc: true,
            ..state
        },
    );
    assert_eq!(reset.damage, regular.damage);
    assert!(reset.resets_cooldown && reset.triggers_imminent_demise);
    // Initial charge plus both triggers caps at two, then one is consumed.
    assert_eq!(reset.sudden_death_remaining, 1);
    assert_eq!(reset.overwhelmed_added, 4);
    assert_eq!(reset.bladestorm_reduction_ms, 20000);
    assert_eq!(reset.reap_chance_if_ready, 1.);
}

#[test]
fn inconsistent_buffs_stacks_and_haste_are_rejected() {
    let check = |ids: &[u32], state| {
        fury(ids)
            .execute(&stats(), WEAPONS, CriticalDamage::default(), state)
            .unwrap_err()
    };
    assert_eq!(
        check(
            &[],
            ExecuteState {
                sudden_death: 1,
                ..Default::default()
            }
        ),
        Error::Entry
    );
    assert_eq!(
        check(
            &[112301],
            ExecuteState {
                sudden_death: 3,
                ..Default::default()
            }
        ),
        Error::Stats
    );
    assert_eq!(
        check(
            &[],
            ExecuteState {
                executioner: 1,
                ..Default::default()
            }
        ),
        Error::Entry
    );
    assert_eq!(
        check(
            &[117411],
            ExecuteState {
                executioner: 6,
                ..Default::default()
            }
        ),
        Error::Stats
    );
    let mut bad = stats();
    bad.attack_haste = f64::NAN;
    assert_eq!(
        fury(&[])
            .execute(
                &bad,
                WEAPONS,
                CriticalDamage::default(),
                ExecuteState::default()
            )
            .unwrap_err(),
        Error::Stats
    );
}
