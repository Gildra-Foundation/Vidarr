use retail_formulas::*;
const STATS: Stats = Stats {
    effective_ap: 1000.,
    spell_power: 2000.,
    mastery_points: 20.,
};
fn check(bound: Bound, expected: Op, n: f64) {
    let Value::Number(op, v) = bound.evaluate(STATS).unwrap() else {
        panic!("expected a number")
    };
    assert_eq!(op, expected);
    assert!((v - n).abs() < 1e-8, "{v} vs {n}");
}
fn first(id: u32) -> Bound {
    spell(id).unwrap().effects().next().unwrap()
}
#[test]
fn all_ranks_and_specs() {
    assert_eq!(SPECS.len(), 40);
    assert_eq!(TALENTS.len(), 3350);
    assert_eq!(
        TALENTS.iter().map(|t| t.ranks as usize).sum::<usize>(),
        3608
    );
    for s in SPECS {
        assert_eq!(s.heroes.len(), 2);
        assert!(spell(s.mastery)
            .unwrap()
            .effects()
            .any(|e| e.effect.op == Op::Mastery));
        for t in TALENTS.iter().filter(|t| t.specs.contains(&s.id)) {
            for r in 1..=t.ranks {
                let a = select(s.id, &[(t.entry, r)]).unwrap();
                for e in a[0].effects() {
                    e.evaluate(STATS).unwrap();
                }
            }
        }
    }
    assert_eq!(SPELLS.iter().map(|s| s.effects.len()).sum::<usize>(), 12583);
    for s in SPELLS {
        for e in s.effects() {
            e.evaluate(STATS).unwrap();
        }
    }
}
#[test]
fn base_amounts() {
    check(first(133), Op::Damage, 7762.5);
    check(first(12294), Op::Damage, 5201.21);
    check(first(335096), Op::Damage, 4454.13);
    check(
        spell(335096).unwrap().effects().nth(1).unwrap(),
        Op::Resource,
        8.,
    );
    check(first(2061), Op::Heal, 13640.);
    check(first(17), Op::Absorb, 9276.);
    check(first(146739), Op::DamageTick, 760.21);
    check(first(385042), Op::DamageTick, 405.);
    assert_eq!(first(146739).effect.period, 2.);
    check(first(76856), Op::Mastery, 0.28);
    assert_eq!(
        first(116).evaluate(STATS),
        Ok(Value::Link(Op::Trigger, 228597))
    );
    assert_eq!(
        spell(335096)
            .unwrap()
            .effects()
            .nth(2)
            .unwrap()
            .evaluate(STATS),
        Ok(Value::Unresolved(30.))
    );
    assert_eq!(
        first(133).evaluate(Stats {
            spell_power: f64::NAN,
            ..STATS
        }),
        Err(Error::Stats)
    );
}
#[test]
fn revenge_with_active_one_handed_specialization() {
    let revenge = spell(6572).unwrap();
    for (r, expected) in [(1, 2901.1392), (2, 2985.6384)] {
        let build = select(73, &[(112181, r)]).unwrap();
        let factor: f64 = build[0]
            .effects()
            .filter_map(|m| m.amount_factor(revenge, false))
            .product();
        let Value::Number(Op::Damage, base) = first(6572).evaluate(STATS).unwrap() else {
            panic!()
        };
        assert!((base * factor - expected).abs() < 1e-7);
        assert!(build[0]
            .effects()
            .all(|m| m.amount_factor(spell(133).unwrap(), false).is_none()));
    }
}
#[test]
fn incompatible_entries() {
    assert_eq!(select(72, &[(112181, 1)]).err(), Some(Error::Spec));
    for r in [0, 3] {
        assert_eq!(select(73, &[(112181, r)]).err(), Some(Error::Rank));
    }
    assert_eq!(
        select(73, &[(112181, 1), (112181, 2)]).err(),
        Some(Error::Choice)
    );
    for s in SPECS {
        let ids: Vec<_> = s
            .heroes
            .iter()
            .map(|h| {
                (
                    TALENTS
                        .iter()
                        .find(|t| t.hero == *h && t.specs.contains(&s.id))
                        .unwrap()
                        .entry,
                    1,
                )
            })
            .collect();
        assert_eq!(select(s.id, &ids).err(), Some(Error::Hero));
    }
}
#[test]
fn hero_selectors_override_incomplete_entry_metadata() {
    assert!(select(1473, &[(117551, 1)]).is_ok());
    assert!(select(1468, &[(117551, 1)]).is_ok());
    assert_eq!(select(1467, &[(117551, 1)]).err(), Some(Error::Spec));
}
#[test]
fn units_from_class_modules() {
    check(first(85288), Op::Fraction, 0.25);
    for rank in [1, 2] {
        let build = select(72, &[(112292, rank)]).unwrap();
        check(
            build[0].effects().nth(1).unwrap(),
            Op::Seconds,
            0.5 * rank as f64,
        );
    }
}
#[test]
fn fury_conditions() {
    use retail_formulas::fury::{Fury, Strike::*};
    let base = Fury::new(&[]).unwrap();
    let f = Fury::new(&[
        (112268, 1),
        (112299, 2),
        (112259, 1),
        (112255, 1),
        (112292, 2),
    ])
    .unwrap();
    for hit in [Bloodthirst, Bloodbath] {
        assert_eq!(base.trigger_chance(hit, true), Some(0.30));
        assert_eq!(f.trigger_chance(hit, true), Some(1.));
        assert_eq!(f.trigger_chance(hit, false), Some(0.45));
        assert_eq!(f.reset_chance(hit, true), None);
    }
    for hit in [RagingBlow, CrushingBlow] {
        assert_eq!(base.reset_chance(hit, true), Some(0.));
        assert_eq!(f.reset_chance(hit, false), Some(0.25));
        assert_eq!(f.reset_chance(hit, true), Some(0.35));
        assert_eq!(f.trigger_chance(hit, true), None);
    }
    assert_eq!(f.cruelty(true), 1.10);
    assert_eq!(f.cruelty(false), 1.);
    assert_eq!(f.extension_seconds(false, true), 0.);
    assert_eq!(f.extension_seconds(true, false), 1.);
    assert_eq!(f.extension_seconds(true, true), 2.);
}
#[test]
fn spite_override_applies_after_rank_curve() {
    for rank in [1, 2] {
        let expected = 1. + 0.025 * f64::from(rank);
        let b = select(72, &[(112266, rank)]).unwrap();
        for m in b[0].effects() {
            assert_eq!(m.raw(), 25. * f64::from(rank));
            check(m, Op::Multiplier, expected);
            assert_eq!(
                m.amount_factor(spell(23881).unwrap(), false),
                (m.effect.index == 1).then_some(expected)
            );
        }
    }
}
#[test]
fn base_timers_preserve_units_and_infinite_auras() {
    let timing = |id| spell(id).unwrap().timing;
    assert_eq!(timing(259556).duration, Some(Lifetime::Infinite));
    check(first(259556), Op::Multiplier, 1.03);
    assert_eq!(timing(23881).cooldown_ms, Some(4500));
    assert_eq!(timing(23881).gcd_ms, Some(1500));
    assert_eq!(
        timing(85288).charges,
        Some(Charges {
            count: 1,
            recharge_ms: 8000
        })
    );
    assert_eq!(timing(1719).duration, Some(Lifetime::Finite(12000)));
    assert_eq!(timing(1719).cooldown_ms, Some(90000));
    assert_eq!(timing(113344).duration, Some(Lifetime::Finite(6000)));
    assert_eq!(
        SPELLS
            .iter()
            .filter(|s| s.timing.duration == Some(Lifetime::Infinite))
            .count(),
        153
    );
    assert_eq!(
        SPELLS.iter().filter(|s| s.timing.charges.is_some()).count(),
        165
    );
}
#[test]
fn recklessness_crit_damage_is_targeted() {
    let bonus = spell(1719)
        .unwrap()
        .effects()
        .find(|e| e.effect.index == 13)
        .unwrap();
    for id in [335098, 335100, 85384, 96103] {
        assert_eq!(bonus.critical_bonus_factor(id), Some(1.2));
    }
    for id in [23881, 335096, 113344] {
        assert_eq!(bonus.critical_bonus_factor(id), None);
    }
}
#[test]
fn rampage_cost_and_delayed_hit_order() {
    let action = spell(184367).unwrap();
    assert_eq!(
        action.cost,
        Cost::Fixed {
            kind: 1,
            resource: "Rage",
            amount: 80.
        }
    );
    assert_eq!(
        action
            .effects
            .iter()
            .skip(1)
            .take(4)
            .map(|e| (e.trigger, e.delay_ms))
            .collect::<Vec<_>>(),
        vec![(184707, 0), (184709, 300), (201364, 900), (201363, 900)]
    );
    assert!(SPELLS
        .iter()
        .any(|s| matches!(s.cost,Cost::BaseManaFraction(x) if x>0.)));
    assert!(SPELLS.iter().any(|s| matches!(s.cost, Cost::Complex)));
}

#[test]
fn separate_proc_and_category_timers() {
    let proc = spell(383877).unwrap();
    assert_eq!(proc.proc_percent, Some(75));
    assert_eq!(proc.timing.internal_ms, Some(500));
    assert_eq!(proc.timing.cooldown_ms, None);
    assert_eq!(proc.timing.category_ms, None);
    assert_eq!(spell(383873).unwrap().proc_percent, Some(101));
    assert_eq!(spell(17).unwrap().timing.category_ms, Some(7500));
}

#[test]
fn execute_and_sudden_death_metadata() {
    let rate = spell(29725).unwrap().real_ppm.unwrap();
    assert_eq!(rate.base, 1.7);
    assert!(rate.haste);
    assert!(rate.modifiers.contains("393709"));
    assert_eq!(spell(52437).unwrap().max_stacks, Some(2));
    assert_eq!(
        spell(5308).unwrap().cost,
        Cost::Range {
            kind: 1,
            resource: "Rage",
            minimum: 20.,
            maximum: 40.
        }
    );
    assert_eq!(SPELLS.iter().filter(|s| s.real_ppm.is_some()).count(), 47);
    assert_eq!(
        SPELLS.iter().filter(|s| s.max_stacks.is_some()).count(),
        431
    );
}

#[test]
fn missile_velocity_preserves_units() {
    assert_eq!(spell(107570).unwrap().yards_per_second, Some(30.));
    assert_eq!(spell(227847).unwrap().yards_per_second, None);
}

#[test]
fn cast_times_are_independent_of_global_cooldowns() {
    assert_eq!(
        SPELLS.iter().filter(|s| s.timing.cast_ms.is_some()).count(),
        171
    );
    let steady = spell(56641).unwrap().timing;
    assert_eq!(steady.cast_ms, Some(1700));
    assert_eq!(steady.gcd_ms, Some(1500));
    let instant = spell(185358).unwrap().timing;
    assert_eq!(instant.cast_ms, None);
    assert_eq!(instant.gcd_ms, Some(1500));
}

#[test]
fn weapon_percentages_are_already_scaled_in_the_extract() {
    for (id, multiplier) in [(75, 7.2), (114089, 4.16), (114093, 4.16), (467718, 3.)] {
        check(first(id), Op::WeaponFraction, multiplier);
    }
}

#[test]
fn marksman_cooldown_and_mark_units() {
    check(
        spell(56641).unwrap().effects().nth(1).unwrap(),
        Op::Seconds,
        2.,
    );
    check(first(1219616), Op::Fraction, 0.30);
}

#[test]
fn rapid_fire_tick_inputs() {
    check(first(257044), Op::Flat, 7.);
    assert_eq!(spell(257044).unwrap().effects[1].period, 0.333);
    check(first(263585), Op::Resource, 3.);
    check(
        spell(1273132).unwrap().effects().nth(1).unwrap(),
        Op::Seconds,
        0.5,
    );
}
