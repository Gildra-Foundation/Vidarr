use retail_formulas::{
    critical::CriticalDamage,
    fury::{
        dominance::{Dominance, DominanceState},
        equipped::Precombat,
        priority::Action,
        Fury,
    },
    spell, Error,
};

fn stats() -> Precombat {
    Precombat {
        strength: 1000.,
        armor: 0.,
        attack_power: 1000.,
        crit: 0.25,
        attack_haste: 0.8,
        mastery_points: 10.,
        mastery: 0.14,
        magical_affinity: false,
        damage_versatility: 0.08,
    }
}

fn fury(entries: &[(u32, u8)]) -> Fury {
    Fury::new(entries).unwrap()
}

const WEAPONS: [f64; 2] = [100.16, 50.07];

fn law() -> Dominance {
    fury(&[(117411, 1)])
        .dominance(
            &stats(),
            WEAPONS,
            CriticalDamage::default(),
            DominanceState::default(),
        )
        .unwrap()
}

fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 1e-12 * b.abs().max(1.), "{a} vs {b}");
}

#[test]
fn renewal_law_matches_the_fury_attempt_rate_and_paired_cast_rate() {
    let d = law();
    // Independently solving sum_{j=0..31} product_{k=1..j}(1-k*C) = 20/3.
    close(d.constant, 0.032220914373087675);
    let distribution = d.attempt_distribution().collect::<Vec<_>>();
    assert_eq!(distribution.len(), 32);
    let mut total = 0.;
    let mut attempts = 0.;
    let mut pairs = 0.;
    for (n, mass) in distribution {
        assert!(mass > 0.);
        total += mass;
        attempts += f64::from(n) * mass;
        pairs += f64::from((n + 1) / 2) * mass;
    }
    close(total, 1.);
    close(1. / attempts, 0.15);
    // When all casts are two-handed opportunities, a success discards
    // the other hand. Between casts the 500 ms ICD has always expired.
    close(1. / pairs, 0.27891176970386245);
    close(d.chance(31, 1), 1.);
}

#[test]
fn each_raging_blow_hand_can_proc_until_one_succeeds() {
    let d = law();
    for a in [Action::RagingBlow, Action::CrushingBlow] {
        let [miss, hit] = d.outcomes(0, 0, a, 1200).unwrap();
        close(hit.probability, 0.09458636847318733);
        assert!(hit.proc && !miss.proc);
        assert_eq!((miss.failures, hit.failures, hit.icd_ms), (2, 0, 0));
        for n in 0..32 {
            let [miss, hit] = d.outcomes(n, 0, a, 1200).unwrap();
            let mh = ((f64::from(n) + 1.) * d.constant).min(1.);
            let oh = ((f64::from(n) + 2.) * d.constant).min(1.);
            close(hit.probability, mh + (1. - mh) * oh);
            close(miss.probability + hit.probability, 1.);
            if n >= 30 {
                assert_eq!(miss.probability, 0.);
            } else {
                assert_eq!(miss.failures, n + 2);
            }
        }
    }
}

#[test]
fn only_flagged_attacks_advance_the_shared_counter() {
    let d = law();
    for a in [Action::Bloodthirst, Action::Execute, Action::Rampage] {
        let [miss, hit] = d.outcomes(6, 0, a, 1500).unwrap();
        close(hit.probability, 7. * d.constant);
        assert_eq!((miss.failures, hit.failures), (7, 0));
    }
    for a in [Action::Whirlwind, Action::Bloodbath, Action::ThunderClap] {
        let [miss, hit] = d.outcomes(6, 0, a, 1500).unwrap();
        assert_eq!(
            (miss.failures, miss.probability, hit.probability),
            (6, 1., 0.)
        );
    }
}

#[test]
fn fourth_rampage_strike_can_lock_the_next_instant_group_only() {
    let d = law();
    assert_eq!((d.icd_ms, d.rampage_delay_ms), (500, 900));
    for elapsed in [900, 1200, 1399, 1400, 1500] {
        // A prior lock is gone by hit four even if present on cast.
        let [miss, hit] = d.outcomes(0, 100, Action::Rampage, elapsed).unwrap();
        assert_eq!(miss.icd_ms, 0);
        close(hit.probability, d.constant);
        assert_eq!(hit.icd_ms, 1400_u64.saturating_sub(elapsed));
        for a in [Action::Bloodthirst, Action::RagingBlow] {
            let [next_miss, next_hit] = d.outcomes(0, hit.icd_ms, a, 1200).unwrap();
            assert_eq!(next_hit.probability == 0., elapsed < 1400);
            assert_eq!(next_miss.failures == 0, elapsed < 1400);
            assert_eq!(next_miss.icd_ms, 0);
        }
    }
    // With no eligible attack even a short interval only reduces the lock.
    let [same, _] = d.outcomes(0, 300, Action::Whirlwind, 200).unwrap();
    assert_eq!((same.probability, same.icd_ms), (1., 100));
}

#[test]
fn damage_uses_impact_enrage_and_does_not_apply_executioner_to_itself() {
    let base = 8.4042 * 1600. * 1.22 * 1.08 * 1.25;
    close(law().damage, base);
    let f = fury(&[(117411, 1), (112268, 1), (117381, 1)]);
    let damage = |enraged| {
        f.dominance(
            &stats(),
            WEAPONS,
            CriticalDamage::default(),
            DominanceState {
                enraged,
                ..Default::default()
            },
        )
        .unwrap()
        .damage
    };
    // Even Fresh Meat's guaranteed refresh occurs after Bloodthirst impact.
    close(damage(false), base);
    close(damage(true), base * 1.14);
    let strike = spell(445579).unwrap();
    assert!(strike.effects().any(|e| e.effect.trigger == 445584));
    for e in spell(445584).unwrap().effects() {
        assert!(e.effect.targets.contains(&260798));
        for id in [445579, 23881, 96103, 85384, 201363] {
            assert!(!e.effect.targets.contains(&id));
        }
    }
}

#[test]
fn buffs_rank_and_mastery_modify_the_reward_without_changing_the_hazard() {
    let f = fury(&[
        (117411, 1),
        (119112, 1),
        (112240, 2),
        (112281, 1),
        (112285, 1),
        (134033, 1),
    ]);
    let state = DominanceState {
        enraged: true,
        recklessness: true,
        avatar: true,
        overwhelmed: 5,
    };
    let mut stats = stats();
    stats.attack_power = 1030.;
    stats.crit = 0.95;
    let d = f
        .dominance(&stats, WEAPONS, CriticalDamage::mountain(), state)
        .unwrap();
    // trunc(6*100.16) + 1000 strength, then 3% AP. Mastery gets +15
    // points. Recklessness caps crit, so all strikes receive the 2.04x.
    close(
        d.damage,
        8.4042 * 1648. * 1.22 * 1.08 * 1.06 * 1.35 * 1.20 * 1.05 * 2.04,
    );
    assert_eq!(d.constant, law().constant);
    let other = f
        .dominance(&stats, [100.16, 500.], CriticalDamage::mountain(), state)
        .unwrap();
    close(d.damage, other.damage);
}

#[test]
fn invalid_states_and_unmodelled_overlaps_fail_explicitly() {
    let d = law();
    assert_eq!(
        d.outcomes(32, 0, Action::Bloodthirst, 1000),
        Err(Error::Stats)
    );
    assert_eq!(
        d.outcomes(0, 501, Action::RagingBlow, 1000),
        Err(Error::Stats)
    );
    assert_eq!(d.outcomes(0, 0, Action::Rampage, 899), Err(Error::Stats));
    assert_eq!(
        d.outcomes(0, 0, Action::Bladestorm, 1500),
        Err(Error::Entry)
    );
    let compute = |f: Fury, state| f.dominance(&stats(), WEAPONS, CriticalDamage::default(), state);
    assert_eq!(
        compute(fury(&[]), DominanceState::default()).unwrap_err(),
        Error::Entry
    );
    assert_eq!(
        compute(
            fury(&[(117411, 1)]),
            DominanceState {
                overwhelmed: 6,
                ..Default::default()
            }
        )
        .unwrap_err(),
        Error::Stats
    );
}
