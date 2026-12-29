use retail_formulas::{
    fury::{
        auto_attacks::{Active, ResultKind::*},
        equipped::Precombat,
        rage::Rage,
        Fury,
    },
    stock::{self, Weapon},
    Error,
};

fn close(value: f64, expected: f64) {
    assert!(
        (value - expected).abs() <= 1e-11 * expected.abs().max(1.),
        "{value} != {expected}"
    );
}

fn stats() -> Precombat {
    Precombat {
        strength: 600.,
        attack_power: 600.,
        armor: 0.,
        crit: 0.30,
        attack_haste: 1.,
        mastery_points: 20.,
        mastery: 0.28,
        magical_affinity: false,
        damage_versatility: 0.,
    }
}

fn blade() -> Weapon {
    Weapon {
        min: 100.,
        max: 140.,
        speed: 3.6,
        dps: 120. / 3.6,
    }
}

#[test]
fn different_weapons_use_one_table_and_two_periods() {
    let off = Weapon {
        min: 60.,
        max: 100.,
        speed: 2.6,
        dps: 80. / 2.6,
    };
    let a = Fury::new(&[])
        .unwrap()
        .auto_attacks("pandaren", &stats(), [&blade(), &off], Active::default())
        .unwrap();
    // Mean physical damage = (mean weapon roll + 100 per weapon second)
    // * 2.44, halved for OH. 30% crit is unconditional, not 30% of hits.
    for (hand, base, gain) in [(a.main, 1171.2, 6.3), (a.off, 414.8, 2.3)] {
        let [m, h, c] = hand.outcomes;
        assert_eq!([m.kind, h.kind, c.kind], [Miss, Hit, Crit]);
        close(m.probability, 0.19);
        close(h.probability, 0.51);
        close(c.probability, 0.30);
        assert_eq!((m.damage, m.rage), (0., 0.));
        close(h.damage, base);
        close(c.damage, 2. * base);
        close(h.rage, gain);
        close(c.rage, gain);
    }
    close(a.dps(), 1.11 * (1171.2 / 3.6 + 414.8 / 2.6));
    close(a.rage_per_second(), 0.81 * (6.3 / 3.6 + 2.3 / 2.6));
    let pairs = a.joint();
    close(pairs.iter().map(|p| p.probability).sum(), 1.);
    close(
        pairs.iter().map(|p| p.damage * p.probability).sum(),
        1.11 * 1586.,
    );
    // The four masses at {0, 2.3, 6.3, 8.6} preserve overcap probabilities.
    for (ticks, mass) in [(0, 0.0361), (46, 0.1539), (126, 0.1539), (172, 0.6561)] {
        close(
            pairs
                .iter()
                .filter(|p| p.rage_twentieths() == ticks)
                .map(|p| p.probability)
                .sum(),
            mass,
        );
    }
    let ch = pairs
        .iter()
        .find(|p| (p.main, p.off) == (Crit, Hit))
        .unwrap();
    close(ch.probability, 0.153);
    close(ch.damage, 2757.2);
}

#[test]
fn focus_restores_crit_space_only_during_enrage() {
    let fury = Fury::new(&[(112272, 1), (119112, 1)]).unwrap();
    let mut s = stats();
    s.crit = 0.95;
    let calc = |enraged| {
        fury.auto_attacks(
            "dwarf",
            &s,
            [&blade(), &blade()],
            Active {
                enraged,
                ..Default::default()
            },
        )
        .unwrap()
    };
    let plain = calc(false);
    close(plain.main.outcomes[2].probability, 0.81);
    close(plain.main.outcomes[1].probability, 0.);
    let strong = calc(true);
    close(strong.main.outcomes[0].probability, 0.);
    close(strong.main.outcomes[2].probability, 0.95);
    // Powerful Enrage grants 15 points of mastery, bringing 20 to 35.
    close(strong.main.outcomes[2].damage, 1171.2 * 1.49 * 2.04);
    close(strong.main.interval_seconds, 3.6);

    // Within a state the hands are independent. In a 50/50 mixture,
    // a double miss can come only from the non-enraged half.
    let both_miss = (plain.joint()[0].probability + strong.joint()[0].probability) / 2.;
    close(both_miss, 0.01805);
}

#[test]
fn speed_buffs_change_frequency_without_scaling_rage_per_hit() {
    let fury = Fury::new(&[
        (112182, 1),
        (134031, 1),
        (112267, 1),
        (112224, 2),
        (112240, 2),
        (112285, 1),
    ])
    .unwrap();
    let mut s = stats();
    s.attack_haste = 1. / 1.02; // passive Wild Strikes rank 2 already included
    s.damage_versatility = 0.10;
    let a = fury
        .auto_attacks(
            "pandaren",
            &s,
            [&blade(), &blade()],
            Active {
                berserker_stance: true,
                enraged: true,
                wild_strikes: true,
                avatar: true,
                ..Default::default()
            },
        )
        .unwrap();
    // 3600 / (1.02 * 1.03 * 1.15 * 1.20), nearest millisecond.
    close(a.main.interval_seconds, 2.483);
    close(a.main.outcomes[1].rage, 6.3);
    close(a.off.outcomes[2].rage, 3.2);
    close(
        a.main.outcomes[1].damage,
        1171.2 * 1.10 * 1.06 * 1.28 * 1.15 * 1.20,
    );
    close(a.main.outcomes[0].probability, 0.19);
}

#[test]
fn round_before_recklessness_and_cap_each_pair_before_averaging() {
    for (talents, main, off) in [
        (vec![(112281, 1)], 189, 96), // 6.3 and 3.2, each times 1.5
        (vec![(112281, 1), (112185, 1)], 228, 114), // 7.56 and 3.78 become 7.6 and 3.8
    ] {
        let f = Fury::new(&talents).unwrap();
        let a = f
            .auto_attacks(
                "dwarf",
                &stats(),
                [&blade(), &blade()],
                Active {
                    recklessness: true,
                    ..Default::default()
                },
            )
            .unwrap();
        assert_eq!(a.main.outcomes[1].rage_twentieths(), main);
        assert_eq!(a.off.outcomes[1].rage_twentieths(), off);
        close(a.off.outcomes[2].probability, 0.30);
        let rules = f.rage_rules(true).unwrap();
        let points = |x| Rage::from_points(x).unwrap();
        let mut accepted = 0.;
        for pair in a.joint() {
            let b = rules
                .balance(points(96.), points(0.), points(pair.rage))
                .unwrap()
                .unwrap();
            accepted += pair.probability * (b.remaining.points() - 96.);
        }
        // Any successful attack fills the missing four points.
        close(accepted, 4. * (1. - 0.19 * 0.19));
    }
}

#[test]
fn stock_weapon_range_and_rounded_power_are_distinct_from_tooltip_dps() {
    let f = Fury::new(&[(134033, 1)]).unwrap();
    let gear = stock::profile("MID2_Warrior_Fury").unwrap().gear().unwrap();
    let weapons = [14, 15].map(|slot| {
        gear.items()
            .find(|i| i.slot == slot)
            .unwrap()
            .weapon
            .as_ref()
            .unwrap()
    });
    let mut s = stats();
    s.strength = 650.;
    s.attack_power = 669.; // displayed floor(650 * 1.03), effective AP rounds to 670
    let a = f
        .auto_attacks("dwarf", &s, weapons, Active::default())
        .unwrap();
    close(a.main.outcomes[1].damage, (560.5 * 1.03 + 402.) * 2.44);
    close(a.off.outcomes[1].damage, (496.5 * 1.03 + 402.) * 1.22);
}

#[test]
fn reject_invalid_inputs_and_unselected_buffs() {
    let f = Fury::new(&[]).unwrap();
    let run = |s: Precombat, w: Weapon, state| f.auto_attacks("dwarf", &s, [&blade(), &w], state);
    assert_eq!(
        run(
            stats(),
            blade(),
            Active {
                avatar: true,
                ..Default::default()
            }
        ),
        Err(Error::Entry)
    );
    for v in [0., f64::NAN, -1.] {
        assert_eq!(
            run(
                stats(),
                Weapon {
                    speed: v,
                    ..blade()
                },
                Active::default()
            ),
            Err(Error::Stats)
        );
        assert_eq!(
            run(
                Precombat {
                    attack_haste: v,
                    ..stats()
                },
                blade(),
                Active::default()
            ),
            Err(Error::Stats)
        );
    }
    assert_eq!(
        run(
            stats(),
            Weapon {
                min: 200.,
                ..blade()
            },
            Active::default()
        ),
        Err(Error::Stats)
    );
}

#[test]
fn separate_general_haste_from_swing_speed_and_surge_damage() {
    use retail_formulas::fury::haste::Buffs;
    let f = Fury::new(&[
        (112224, 2),
        (112267, 1),
        (112275, 1),
        (136076, 1),
        (136449, 1),
        (112182, 1),
        (134031, 1),
    ])
    .unwrap();
    let rules = f.haste_rules().unwrap();
    assert_eq!((rules.frenzy_max, rules.frenzy_ms), (10, 12_000));
    assert_eq!((rules.euphoria_ms, rules.surge_ms), (8_000, 6_000));
    assert_eq!((rules.wild_ms, rules.wild_icd_ms), (10_000, 8_000));
    let s = f.precombat("pandaren", &[], false).unwrap();
    close(s.attack_haste, 1. / 1.02);
    let active = Active {
        enraged: true,
        berserker_stance: true,
        wild_strikes: true,
        ..Default::default()
    };
    let first = f
        .auto_attacks("pandaren", &s, [&blade(); 2], active)
        .unwrap();
    for n in 0..=10 {
        let buffs = Buffs {
            frenzy: n,
            violent_euphoria: true,
            surge_of_adrenaline: true,
        };
        let speed = rules.speed(&s, active, buffs).unwrap();
        let general = 1. / (1.02 * 1.15 * (1. + 0.02 * f64::from(n)) * 1.15);
        close(speed.attack_haste, general);
        close(speed.swing_time, general / (1.03 * 1.20 * 1.30));
        close(speed.swing_damage, 1.30);
        let all = f
            .auto_attacks_with_buffs("pandaren", &s, [&blade(); 2], active, buffs)
            .unwrap();
        for (old, new) in [(first.main, all.main), (first.off, all.off)] {
            close(
                new.interval_seconds,
                (3600. * speed.swing_time).round() / 1000.,
            );
            for (p, q) in old.outcomes.into_iter().zip(new.outcomes) {
                assert_eq!(
                    (p.kind, p.rage, p.probability),
                    (q.kind, q.rage, q.probability)
                );
                close(q.damage, 1.3 * p.damage);
            }
        }
    }
    assert!(rules
        .speed(
            &s,
            active,
            Buffs {
                frenzy: 11,
                ..Default::default()
            }
        )
        .is_err());
    for buffs in [
        Buffs {
            frenzy: 1,
            ..Default::default()
        },
        Buffs {
            violent_euphoria: true,
            ..Default::default()
        },
        Buffs {
            surge_of_adrenaline: true,
            ..Default::default()
        },
    ] {
        assert!(Fury::new(&[])
            .unwrap()
            .haste_rules()
            .unwrap()
            .speed(&s, Active::default(), buffs)
            .is_err());
    }
}
