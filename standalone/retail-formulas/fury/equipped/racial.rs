//! Independent critical-chance and critical-damage checks for the
//! admitted combinations. Item effects and food are disabled.
use super::{Error, Fury, ItemStats};
use crate::{
    armor::Armor,
    fury::{
        analytical::Failure,
        auto_attacks::Active,
        rotation::{
            hybrid::{Candidate, Horizon, Pull},
            Grid, Resolution,
        },
        thunder::ThunderState,
    },
    stock::Weapon,
};

const HAND: Weapon = Weapon {
    min: 300.,
    max: 420.,
    speed: 3.6,
    dps: 100.,
};
const DPS: [f64; 2] = [100., 90.];

fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 2e-12 * b.abs().max(1.), "{a} vs {b}");
}

#[test]
fn stats_and_chance_follow_the_race_after_rating_conversion() {
    // M70: class and racial offsets, 154742 and 20598. For this range
    // use the first two linear pieces of the rating curve directly.
    for (level, race, base, per_point, extra, scale) in [
        (81, "blood_elf", 189., 13.58403151, 0.01, 1.),
        (90, "dwarf", 622., 46., 0., 1.),
        (90, "pandaren", 620., 46., 0., 1.),
        (90, "human", 620., 46., 0., 1.02),
    ] {
        let f = Fury::at_level(&[], level).unwrap();
        let k = f.racial_critical(race).unwrap();
        for v in 0..=380 {
            let raw = f64::from(v) * per_point / 10.;
            let gear = ItemStats {
                ratings: [raw, 0., 0., 0.],
                ..Default::default()
            };
            let s = f.precombat(race, &[gear], false).unwrap();
            let x = (raw * scale).round() / per_point;
            let p = 0.05 + extra + (x.min(30.) + 0.9 * (x - 30.).max(0.)) / 100.;
            close(s.strength, base);
            close(s.crit, p);
            let on_crit = if race == "dwarf" { 2.04 } else { 2. };
            close(k.expected(s.crit), (1. - p) + p * on_crit);
        }
    }
}

#[test]
fn unsupported_pairs_cannot_use_an_ordinary_critical_hit() {
    for (level, wrong) in [
        (81, "gnome "),
        (81, "Troll"),
        (81, "night_elf"),
        (90, "vulpera"),
        (90, "lightforged_draenei"),
        (90, ""),
        (90, "Dwarf"),
        (90, "Orc"),
    ] {
        let f = Fury::at_level(&[], level).unwrap();
        let s = f
            .precombat(if level == 81 { "blood_elf" } else { "dwarf" }, &[], false)
            .unwrap();
        assert_eq!(f.racial_critical(wrong), Err(Error::Entry));
        assert!(matches!(f.precombat(wrong, &[], false), Err(Error::Entry)));
        assert!(matches!(
            f.strike_terms(wrong, &s, DPS),
            Err(Failure::Formula(Error::Entry))
        ));
        assert_eq!(
            f.auto_attacks(wrong, &s, [&HAND; 2], Active::default()),
            Err(Error::Entry)
        );
        assert!(matches!(
            f.two_strikes(wrong, &[], false, DPS),
            Err(Failure::Formula(Error::Entry))
        ));
    }
}

fn ratio(p: f64, bonus: f64) -> f64 {
    let normal = 1. + bonus;
    let dwarf = 1. + 1.04 * bonus;
    ((1. - p) + p * dwarf) / ((1. - p) + p * normal)
}

#[test]
fn both_hands_and_direct_attacks_keep_the_same_critical_draws_and_rage() {
    let f = Fury::new(&[
        (112281, 1),
        (119139, 1),
        (112266, 2),
        (112296, 2),
        (112285, 1),
    ])
    .unwrap();
    let mut s = f.precombat("pandaren", &[], false).unwrap();
    let w = Weapon {
        min: 250.,
        max: 290.,
        speed: 3.,
        dps: 90.,
    };
    for chance in [0., 0.03, 0.25, 0.70, 0.80, 0.81, 0.99, 1., 1.1] {
        s.crit = chance;
        let (charge, grant) = f.opening_charge("pandaren", &s, DPS[0]).unwrap();
        let (dwarf, other) = f.opening_charge("dwarf", &s, DPS[0]).unwrap();
        assert_eq!(grant, other);
        close(dwarf / charge, ratio(chance.min(1.), 1.));
        for recklessness in [false, true] {
            for avatar in [false, true] {
                let active = Active {
                    recklessness,
                    avatar,
                    ..Default::default()
                };
                let white = |r| f.auto_attacks(r, &s, [&HAND, &w], active).unwrap();
                let (a, b) = (white("pandaren"), white("dwarf"));
                for (plain, dwarf) in [(a.main, b.main), (a.off, b.off)] {
                    assert_eq!(plain.interval_seconds, dwarf.interval_seconds);
                    assert_eq!(plain.outcomes[..2], dwarf.outcomes[..2]);
                    let (p, q) = (plain.outcomes[2], dwarf.outcomes[2]);
                    close(p.probability, chance.min(0.81));
                    assert_eq!((p.probability, p.rage), (q.probability, q.rage));
                    close(q.damage / p.damage, 1.02);
                }
                let strikes = |r| {
                    f.strike_terms_active(r, &s, DPS, recklessness, avatar)
                        .unwrap()
                };
                let (a, b) = (strikes("pandaren"), strikes("dwarf"));
                assert_eq!(
                    (a.bt_hit, a.bt_crit, a.refund, a.extension_us),
                    (b.bt_hit, b.bt_crit, b.refund, b.extension_us)
                );
                close(b.bt_critical_factor, 1. + 1.04 * 1.05);
                let (extra, bonus) = if recklessness {
                    (0.30, 1.2)
                } else {
                    (0.10, 1.)
                };
                for i in 0..2 {
                    close(
                        b.rb_mean[i] / a.rb_mean[i],
                        ratio((chance + extra).min(1.), 1.05 * 1.10 * bonus),
                    );
                }
            }
        }
    }
}

#[test]
fn periodic_ticks_odyn_and_storm_bolt_obey_live_chance_in_each_window() {
    let f = Fury::new(&[
        (112281, 1),
        (112285, 1),
        (119139, 1),
        (112271, 1),
        (112198, 1),
        (136451, 1),
        (136735, 1),
        (112270, 1),
    ])
    .unwrap();
    let mut s = f.precombat("pandaren", &[], false).unwrap();
    for chance in [0., 0.25, 0.78, 0.8, 0.85, 1., 1.3] {
        s.crit = chance;
        for reck in [false, true] {
            for avatar in [false, true] {
                let expected = ratio((chance + if reck { 0.20 } else { 0. }).min(1.), 1.);
                let terms = |r| {
                    let odyn = f.odyn(r, &s, DPS, reck, avatar).unwrap();
                    let cold = f.cold_steel(r, &s, DPS, reck, avatar).unwrap();
                    let bleeds = [
                        odyn.bleed,
                        cold.bleed,
                        f.bloodbath_bleed(r, &s, DPS, reck, avatar).unwrap(),
                        f.deep_wounds_bleed(r, &s, DPS, reck, avatar).unwrap(),
                        f.periodic_bleed((388539, 1024287), r, &s, DPS, reck, avatar)
                            .unwrap(),
                    ];
                    (odyn, cold, bleeds)
                };
                let (a, x, base) = terms("pandaren");
                let (b, y, enhanced) = terms("dwarf");
                assert_eq!((a.rage, x.rage, x.icd_ms), (b.rage, y.rage, y.icd_ms));
                for (plain, mountain) in a.hits.into_iter().zip(b.hits) {
                    close(mountain / plain, expected);
                }
                for (plain, mountain) in base.into_iter().zip(enhanced) {
                    assert_eq!(
                        (plain.duration_us, plain.period_us),
                        (mountain.duration_us, mountain.period_us)
                    );
                    for i in 0..2 {
                        close(mountain.damage[i] / plain.damage[i], expected);
                    }
                }
                for up in [false, true] {
                    let bolt = |r| f.storm_bolt(r, &s, DPS, reck, up).unwrap().damage;
                    close(bolt("dwarf") / bolt("pandaren"), expected);
                }
            }
        }
    }
}

#[test]
fn haranir_crit_scales_both_hands_direct_damage_and_bleeds_only() {
    // M70 1238623. School-independent multiplier, not a point of crit
    // chance or a one-point bonus on the doubled portion of a hit.
    for level in [81, 90] {
        let f = Fury::at_level(
            &[
                (112281, 1),
                (112285, 1),
                (119139, 1),
                (112271, 1),
                (112198, 1),
                (136451, 1),
                (136735, 1),
                (112270, 1),
                (117400, 1),
                (136069, 1),
            ],
            level,
        )
        .unwrap();
        for race in ["haranir_horde", "haranir_alliance"] {
            let mut s = f.precombat(race, &[], false).unwrap();
            let k = f.racial_critical(race).unwrap();
            for chance in [0., 0.05, 0.47, 0.8, 0.81, 0.98, 1.0, 1.1] {
                s.crit = chance;
                for reck in [false, true] {
                    let hand = |race| {
                        f.auto_attacks(
                            race,
                            &s,
                            [&HAND; 2],
                            Active {
                                recklessness: reck,
                                ..Default::default()
                            },
                        )
                        .unwrap()
                    };
                    let a = hand("pandaren");
                    let b = hand(race);
                    for (normal, extra) in [(a.main, b.main), (a.off, b.off)] {
                        assert_eq!(normal.outcomes[..2], extra.outcomes[..2]);
                        let x = normal.outcomes[2];
                        let y = extra.outcomes[2];
                        assert_eq!((x.rage, x.probability), (y.rage, y.probability));
                        close(y.damage / x.damage, 1.01);
                    }
                    let p = (chance + if reck { 0.2 } else { 0. }).min(1.);
                    let expected = (1. + 1.02 * p) / (1. + p);
                    for avatar in [false, true] {
                        let dots = |r| {
                            [
                                f.odyn(r, &s, DPS, reck, avatar).unwrap().bleed,
                                f.cold_steel(r, &s, DPS, reck, avatar).unwrap().bleed,
                                f.bloodbath_bleed(r, &s, DPS, reck, avatar).unwrap(),
                                f.deep_wounds_bleed(r, &s, DPS, reck, avatar).unwrap(),
                                f.periodic_bleed((388539, 1024287), r, &s, DPS, reck, avatar)
                                    .unwrap(),
                            ]
                        };
                        for (a, b) in dots("pandaren").into_iter().zip(dots(race)) {
                            assert_eq!((a.period_us, a.duration_us), (b.period_us, b.duration_us));
                            for i in 0..2 {
                                close(b.damage[i] / a.damage[i], expected);
                            }
                        }
                        let bolt = |crit| {
                            f.lightning_strikes(
                                &s,
                                DPS,
                                crit,
                                ThunderState {
                                    recklessness: reck,
                                    avatar,
                                    ..Default::default()
                                },
                            )
                            .unwrap()
                        };
                        let normal = bolt(Default::default());
                        let mut amplified = bolt(k);
                        close(
                            amplified.damage / normal.damage,
                            (1. + 1.02 * 1.10 * p) / (1. + 1.10 * p),
                        );
                        amplified.damage = normal.damage;
                        assert_eq!(amplified, normal);
                    }
                }
            }
        }
    }
}

#[test]
fn lightning_chance_is_independent_of_racial_damage() {
    for extra in [false, true] {
        let mut entries = vec![(112281, 1), (117400, 1), (117402, 1), (117404, 1)];
        if extra {
            entries.push((136069, 1));
        }
        let f = Fury::new(&entries).unwrap();
        let mut s = f.precombat("pandaren", &[], false).unwrap();
        for chance in [0., 0.18, 0.79, 0.80, 0.97, 1.1] {
            s.crit = chance;
            for recklessness in [false, true] {
                for avatar in [false, true] {
                    let state = ThunderState {
                        recklessness,
                        avatar,
                        ..Default::default()
                    };
                    let bolt = |r| {
                        f.lightning_strikes(&s, DPS, f.racial_critical(r).unwrap(), state)
                            .unwrap()
                    };
                    let (a, mut b) = (bolt("pandaren"), bolt("dwarf"));
                    let p = (chance + if recklessness { 0.2 } else { 0. }).min(1.);
                    close(b.damage / a.damage, ratio(p, if extra { 1.10 } else { 1. }));
                    b.damage = a.damage;
                    assert_eq!(a, b);
                }
            }
        }
    }
}

#[test]
fn nightborne_only_amplifies_blast_and_each_bolt_once() {
    // Normalize strength before plate and Berserk. Compare all remaining
    // outputs, including cooldowns, Rend, costs and conditional proc laws.
    let mut random = 0x255665u32;
    for level in [81, 90] {
        for conductivity in [false, true] {
            let mut ids = vec![
                112205, 112281, 112285, 117382, 117400, 117402, 117404, 117413, 117394, 118834,
                137004, 137472,
            ];
            if conductivity {
                ids.push(136069);
            }
            let talents = ids.into_iter().map(|id| (id, 1)).collect::<Vec<_>>();
            let f = Fury::at_level(&talents, level).unwrap();
            for i in 0..256 {
                let gear = ItemStats {
                    strength: 10. * f64::from(i),
                    ratings: std::array::from_fn(|_| {
                        random = random.wrapping_mul(1664525).wrapping_add(1013904223);
                        f64::from((random >> 8) % 6001)
                    }),
                    ..Default::default()
                };
                let state = ThunderState {
                    enraged: i & 1 != 0,
                    recklessness: i & 2 != 0,
                    avatar: i & 4 != 0,
                    burst_on_cooldown: i & 8 != 0,
                };
                let casts = |race, offset| {
                    let item = ItemStats {
                        strength: gear.strength + offset,
                        ..gear
                    };
                    let (s, _) = f
                        .precombat_with_berserk(race, &[item], i & 16 != 0, (i % 11) as u8)
                        .unwrap();
                    let k = f.racial_critical(race).unwrap();
                    let bolt = f.lightning_strikes(&s, DPS, k, state).unwrap();
                    let clap = f.thunder_clap(&s, DPS, k, state).unwrap();
                    let blast = f.thunder_blast(&s, DPS, k, state).unwrap();
                    assert!(blast.forced_lightning && blast.applies_rend && clap.applies_rend);
                    assert_eq!(clap.lightning, bolt);
                    assert_eq!(blast.lightning, bolt);
                    (clap, blast)
                };
                let (a, b) = casts("pandaren", 0.);
                let (mut c, mut d) = casts("nightborne", 2.);
                close(c.lightning.damage / a.lightning.damage, 1.01);
                close(d.damage / b.damage, 1.01);
                d.damage = b.damage;
                c.lightning.damage = a.lightning.damage;
                d.lightning.damage = b.lightning.damage;
                assert_eq!((a, b), (c, d));
            }
        }
    }
}

#[test]
fn guaranteed_crit_models_keep_identical_counts_in_both_hero_branches() {
    // No action-specific critical modifiers. At this artificial rating
    // every non-miss crits, so every reward must grow by exactly 2%.
    for thane in [true, false] {
        let mut ids = vec![112261, 112265, 112277];
        if thane {
            ids.extend([117400, 117402, 112205, 117413, 117382]);
        } else {
            ids.extend([117411, 112284]);
        }
        let f = Fury::new(&ids.into_iter().map(|id| (id, 1)).collect::<Vec<_>>()).unwrap();
        let inputs = [2., 0.].map(|strength| {
            [ItemStats {
                strength,
                ratings: [9200., 0., 0., 0.],
                ..Default::default()
            }]
        });
        let cases = std::array::from_fn::<_, 2, _>(|i| Candidate {
            build: &f,
            race: ["pandaren", "dwarf"][i],
            items: &inputs[i],
            full_plate: false,
            weapons: [&HAND; 2],
            target: Armor::RAID_90.into(),
            resolution: Resolution {
                rage: Grid::Exact,
                weapon_bins: 1,
            },
        });
        let prepare = if thane {
            Horizon::prepare_thane_variable_pull
        } else {
            Horizon::prepare_slayer_variable_pull
        };
        let m = prepare(&cases, Pull::default(), 1).unwrap();
        let compare = |workers| Horizon::compare(&m, 36_000_000, 872201, 16, workers).unwrap();
        let result = compare(1);
        assert_eq!(result, compare(2));
        let (a, b) = (result.0[0], result.0[1]);
        assert_eq!(
            (
                a.decisions,
                a.rampage_casts,
                a.execute_casts,
                a.avatar_seconds,
                a.slayer_hits
            ),
            (
                b.decisions,
                b.rampage_casts,
                b.execute_casts,
                b.avatar_seconds,
                b.slayer_hits
            )
        );
        close(b.dps / a.dps, 1.02);
        if thane {
            close(b.lightning_dps / a.lightning_dps, 1.02);
        } else {
            close(b.slayer_dps / a.slayer_dps, 1.02);
            close(b.bladestorm_dps / a.bladestorm_dps, 1.02);
        }
    }
}

#[test]
fn generated_racial_properties_hold_on_both_scales() {
    // M70 class attributes, racial masks, aura effects. Normalize raw
    // strength before comparing with the food-free Pandaren control.
    let mut state = 0x705eed_u32;
    for (level, base) in [(81, 192.), (90, 620.)] {
        for talents in [&[][..], &[(112224, 1)][..]] {
            let f = Fury::at_level(talents, level).unwrap();
            for (race, id, offset) in [
                ("human", 1, 0.),
                ("orc", 2, 3.),
                ("troll", 8, 1.),
                ("dwarf", 3, 2.),
                ("night_elf_day", 4, -2.),
                ("night_elf_night", 4, -2.),
                ("tauren", 6, 2.),
                ("gnome", 7, -3.),
                ("goblin", 9, -3.),
                ("blood_elf", 10, -3.),
                ("haranir_horde", 20, 0.),
                ("haranir_alliance", 21, 0.),
                ("worgen", 22, 2.),
                ("pandaren", 24, 0.),
                ("highmountain_tauren", 28, 1.),
                ("pandaren_alliance", 25, 0.),
                ("pandaren_horde", 26, 0.),
                ("nightborne", 27, -2.),
                ("kul_tiran", 32, 1.),
                ("dracthyr_horde", 16, 0.),
                ("dracthyr_alliance", 17, 0.),
            ] {
                assert_eq!(f.race_id(race), Ok(id));
                close(
                    f.precombat(race, &[], false).unwrap().strength,
                    base + offset,
                );
                let crit = match id {
                    3 | 6 => 2.04,
                    20 | 21 => 2.02,
                    _ => 2.,
                };
                close(f.racial_critical(race).unwrap().expected(1.), crit);
                for i in 0..256 {
                    let totals = std::array::from_fn(|_| {
                        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                        if i == 0 {
                            25.
                        } else {
                            f64::from((state >> 8) % 8001)
                        }
                    });
                    let a = ItemStats {
                        strength: 200. - offset,
                        ratings: totals.map(|v| (v / 2.).floor()),
                        ..Default::default()
                    };
                    let b = ItemStats {
                        ratings: totals.map(|v| (v / 2.).ceil()),
                        ..Default::default()
                    };
                    let expected_item = ItemStats {
                        strength: 200.,
                        ratings: if id == 1 {
                            totals.map(|v| (v * 102. / 100.).round())
                        } else {
                            totals
                        },
                        ..Default::default()
                    };
                    let plate = i % 2 == 1;
                    let actual = f.precombat(race, &[a, b], plate).unwrap();
                    let reference = f.precombat("pandaren", &[expected_item], plate).unwrap();
                    close(actual.strength, reference.strength);
                    close(actual.attack_power, reference.attack_power);
                    close(
                        actual.crit,
                        reference.crit
                            + if matches!(id, 10 | 22) || race == "night_elf_day" {
                                0.01
                            } else {
                                0.
                            },
                    );
                    close(
                        actual.attack_haste,
                        reference.attack_haste
                            / if matches!(id, 7 | 9) || race == "night_elf_night" {
                                1.01
                            } else {
                                1.
                            },
                    );
                    assert_eq!(actual.magical_affinity, id == 27);
                    let awakened = matches!(id, 16 | 17);
                    close(
                        actual.mastery_points,
                        reference.mastery_points + if awakened { 1. } else { 0. },
                    );
                    close(
                        actual.mastery,
                        reference.mastery + if awakened { 0.014 } else { 0. },
                    );
                    close(
                        actual.damage_versatility,
                        reference.damage_versatility
                            + if matches!(id, 28 | 32) { 0.01 } else { 0. },
                    );
                }
            }
        }
    }
}

#[test]
fn heroic_presence_precedes_plate_berserk_and_the_single_floor() {
    // M70 6562#1 * Item[level - 1], independently extracted in racial-gaps.
    for (level, base, presence) in [(81, 193., 10.130157405), (90, 621., 32.770121575)] {
        let f = Fury::at_level(&[(137004, 1), (112233, 2), (134033, 1)], level).unwrap();
        assert_eq!(f.race_id("draenei"), Ok(11));
        close(f.racial_critical("draenei").unwrap().expected(1.), 2.);
        let baseline = f.precombat("pandaren", &[], false).unwrap();
        for n in 0..256 {
            let item = ItemStats {
                strength: f64::from(n * 7),
                armor: f64::from(n % 19),
                ..Default::default()
            };
            let raw = base + presence + item.strength + item.armor / 10.;
            for (full, plate) in [(false, 1.), (true, 1.05)] {
                for stacks in 0..=10 {
                    let (stats, before_berserk) = f
                        .precombat_with_berserk("draenei", &[item], full, stacks)
                        .unwrap();
                    let strength = (raw * (plate * (1. + 0.03 * f64::from(stacks)))).floor();
                    close(before_berserk, raw * plate);
                    assert_eq!(stats.strength, strength);
                    assert_eq!(stats.attack_power, (strength * 1.03).floor());
                    assert_eq!(stats.mastery, baseline.mastery);
                    assert_eq!(stats.crit, baseline.crit);
                    assert_eq!(stats.attack_haste, baseline.attack_haste);
                    assert_eq!(stats.damage_versatility, baseline.damage_versatility);
                }
            }
        }
    }
}

#[test]
fn every_other_m70_identity_and_ambiguous_names_fail_closed() {
    for level in [81, 90] {
        let f = Fury::at_level(&[], level).unwrap();
        for race in [
            "orc ",
            "night_elf_dawn",
            "undead",
            "Gnome",
            "troll ",
            "dark_iron_dwarf ",
            "vulpera",
            "maghar_orc ",
            "mechagnome",
            "earthen_horde",
            "earthen_alliance",
            "haranir_horde ",
            "haranir",
            "nightborne ",
            "void_elf",
            "lightforged_draenei",
            "zandalari_troll",
            "dracthyr",
            "pandaren_neutral",
            "draenei ",
            "Kul_Tiran",
        ] {
            assert_eq!(crate::fury::profile::race_id(race), None);
            assert_eq!(f.race_id(race), Err(Error::Entry));
            assert!(matches!(f.precombat(race, &[], false), Err(Error::Entry)));
        }
    }
}
