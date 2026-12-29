use retail_formulas::{
    critical::CriticalDamage,
    fury::{
        equipped::Precombat,
        thunder::{ThunderBlast, ThunderClap, ThunderState},
        Fury,
    },
    Error,
};
use std::io::{BufRead, BufReader};

// 1000 AP plus trunc(6 * 100.16) from the main hand.
// The off hand validates Dual Wield but adds no AP to these attacks.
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
        magical_affinity: false,
        damage_versatility: 0.08,
    }
}

fn fury(entries: &[u32]) -> Fury {
    Fury::new(&entries.iter().map(|&id| (id, 1)).collect::<Vec<_>>()).unwrap()
}

fn clap(entries: &[u32], state: ThunderState) -> ThunderClap {
    fury(entries)
        .thunder_clap(&stats(), WEAPONS, CriticalDamage::default(), state)
        .unwrap()
}

fn blast(entries: &[u32], state: ThunderState) -> ThunderBlast {
    fury(entries)
        .thunder_blast(&stats(), WEAPONS, CriticalDamage::default(), state)
        .unwrap()
}

fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-10, "{a} vs {b}");
}

#[test]
fn raw_specialization_cost_and_damage_schools_are_pinned() {
    // The Rust catalog encodes the two power rows as one complex cost.
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/data/spells.jsonl");
    let file = std::fs::File::open(path).unwrap();
    let mut rows = BufReader::new(file).lines().map(Result::unwrap);
    let tc = rows
        .find(|line| line.starts_with(r#"{"id":6343,"#))
        .unwrap();
    assert!(tc.contains(r#""School":["Physical"]"#));
    assert!(tc.contains(r#""Resource":["20 Rage (1) (id=306017) w/ Arms Warrior (id=137049)","20 Rage (1) (id=312437) w/ Fury Warrior (id=137050)"]"#));
    let tb = rows
        .find(|line| line.starts_with(r#"{"id":435222,"#))
        .unwrap();
    assert!(tb.contains(r#""School":["Stormstrike"]"#));
    assert!(!tb.contains(r#""Resource":"#));
    for action in [tc, tb] {
        assert!(action.contains(r#""Category":["2242 (Type 0x0)"]"#));
    }
    let bolt = rows
        .find(|line| line.starts_with(r#"{"id":435791,"#))
        .unwrap();
    assert!(bolt.contains(r#""School":["Nature"]"#));
}

#[test]
fn blast_shares_recharge_but_not_cost_or_school_with_clap() {
    let entries = [112205, 117382];
    let state = ThunderState::default();
    let tb = blast(&entries, state);
    let tc = clap(&entries, state);
    assert_eq!((tb.duration_ms, tb.max_stacks), (15000, 2));
    close(tb.chance, 0.35);
    assert_eq!((tb.base_cooldown_ms, tb.cooldown_ms), (6000, 4800));
    assert_eq!(tb.cooldown_ms, tc.cooldown_ms);
    assert_eq!((tc.cost.points(), tb.cost.points()), (20., 0.));
    assert_eq!((tb.rage.points(), tb.lightning.chance), (2., 0.));
    assert!(!tb.forced_lightning);
    // Fury deregisters both passive effects of 435607. No 1.4 multiplier
    // or extra point of rage on the replacement.
    close(tb.damage, 2.34295 * 1600. * 1.22 * 1.08 * 1.25);
}

#[test]
fn blast_combines_crashing_label_and_class_effects_with_conditional_buffs() {
    let entries = [
        112205, 117382, 117400, 117413, 112209, 112240, 112298, 137472, 112281, 112285, 119112,
        119139, 136070,
    ];
    let f = fury(&entries);
    for recklessness in [false, true] {
        for avatar in [false, true] {
            let state = ThunderState {
                recklessness,
                avatar,
                enraged: true,
                ..Default::default()
            };
            let tb = f
                .thunder_blast(&stats(), WEAPONS, CriticalDamage::mountain(), state)
                .unwrap();
            let tc = clap(&entries, state);
            let crit = if recklessness { 0.45 } else { 0.25 };
            let storm = if avatar { 1.20 * 1.50 } else { 1. };
            // Crashing Thunder contributes +5% on label 3159, +10% on
            // Clap and Blast, and activates Barbaric Training's +10%/+5%.
            let normal = 1600. * 2.34295 * 1.22 * 1.08 * 1.03 * 1.35 * 1.05 * 1.10 * 1.10;
            close(tb.damage, normal * storm * (1. + crit * 1.04 * 1.05));
            assert_eq!(tb.cost.points(), 0.);
            assert_eq!(tb.rage.points(), if recklessness { 15. } else { 10. });
            assert_eq!(tb.base_cooldown_ms, if avatar { 3000 } else { 6000 });
            assert_eq!(tb.cooldown_ms, tc.cooldown_ms);
            assert_eq!((tb.cleave_stacks, tb.cleave_ms), (4, 20000));
            assert!(tb.applies_rend);
            close(tb.chance, 0.35);
        }
    }
}

#[test]
fn flashing_skies_adds_one_bolt_without_replacing_the_normal_chance() {
    let mut entries = vec![112205, 117382, 117400, 118834, 112281, 112285];
    let state = ThunderState {
        avatar: true,
        recklessness: true,
        ..Default::default()
    };
    let normal = blast(&entries, state);
    entries.push(117394);
    let extra = blast(&entries, state);
    assert!(!normal.forced_lightning);
    assert!(extra.forced_lightning);
    assert_eq!(extra.damage, normal.damage);
    assert_eq!(extra.lightning.chance, normal.lightning.chance);
    close(extra.lightning.chance, 0.25 * 1.30);
    // The grant per bolt remains conditional and separate from Blast.
    assert_eq!(
        (extra.rage.points(), extra.lightning.rage.points()),
        (3., 3.)
    );
    assert_eq!(extra.base_cooldown_ms, 6000);
    close(extra.damage, 2.34295 * 1600. * 1.22 * 1.08 * 1.20 * 1.45);
    assert!(Fury::new(&[(117394, 1), (118833, 1)]).is_err());
}

#[test]
fn blast_caps_crit_and_keeps_stacks_independent_of_haste_and_lightning() {
    let f = fury(&[112205, 117382, 117400, 117389, 112281, 112285, 112267]);
    let state = ThunderState {
        recklessness: true,
        avatar: true,
        enraged: true,
        ..Default::default()
    };
    let tb = f
        .thunder_blast(
            &Precombat {
                crit: 0.97,
                ..stats()
            },
            WEAPONS,
            CriticalDamage::default(),
            state,
        )
        .unwrap();
    close(tb.damage, 2.34295 * 1600. * 1.22 * 1.08 * 1.14 * 1.20 * 2.);
    close(tb.lightning.chance, 0.25 * 1.30 * 1.30);
    close(tb.chance, 0.35);
    assert_eq!(tb.duration_ms, 15000);
    assert_eq!(tb.cooldown_ms, 4173);
}

#[test]
fn blast_requires_both_abilities_and_a_driver_for_the_guaranteed_bolt() {
    for entries in [&[112205][..], &[117382], &[112205, 117382, 117394]] {
        let err = fury(entries)
            .thunder_blast(
                &stats(),
                WEAPONS,
                CriticalDamage::default(),
                ThunderState::default(),
            )
            .unwrap_err();
        assert_eq!(err, Error::Entry);
    }
}

#[test]
fn ordinary_clap_spends_rage_without_gaining_it_or_triggering_cleave() {
    let tc = clap(&[112205, 112298, 112209, 137472], ThunderState::default());
    close(tc.damage, 2.3568 * 1600. * 1.22 * 1.08 * (0.75 + 0.25 * 2.));
    assert_eq!((tc.cost.points(), tc.rage.points()), (20., 0.));
    assert_eq!((tc.base_cooldown_ms, tc.cooldown_ms), (6000, 4800));
    assert_eq!((tc.cleave_stacks, tc.cleave_ms), (0, 0));
    assert!(!tc.applies_rend);
    assert_eq!(tc.lightning.chance, 0.);
    assert_eq!(tc.lightning.expected_damage(), 0.);
    assert_eq!(tc.armor_affected_fraction(), 1.);
}

#[test]
fn crashing_replaces_the_cost_and_keeps_physical_and_nature_damage_distinct() {
    let entries = [
        112205, 117400, 117413, 112298, 112209, 137472, 136069, 117397,
    ];
    let tc = clap(&entries, ThunderState::default());
    let base = 1600. * 1.22 * 1.08;
    let physical = 2.3568 * base * 1.10 * 1.10 * (1. + 0.25 * 1.05);
    let nature = 1.551 * base * 1.33 * 1.05 * 1.10 * (1. + 0.25 * 1.10);
    close(tc.damage, physical);
    close(tc.lightning.damage, nature);
    close(tc.lightning.expected_damage(), 0.25 * nature);
    close(
        tc.armor_affected_fraction(),
        physical / (physical + 0.25 * nature),
    );
    assert_eq!((tc.cost.points(), tc.rage.points()), (0., 8.));
    assert_eq!(tc.lightning.rage.points(), 0.);
    assert_eq!((tc.cleave_stacks, tc.cleave_ms), (4, 20000));
    assert!(tc.applies_rend);
    // Ground Current hits only secondary targets.
    let without_ground = clap(&entries[..7], ThunderState::default());
    assert_eq!(tc.lightning.damage, without_ground.lightning.damage);
}

#[test]
fn enrage_alternatives_and_avatar_have_distinct_cooldown_effects() {
    let state = ThunderState {
        enraged: true,
        ..Default::default()
    };
    let normal = clap(&[112205, 117400], state);
    let frenzied = clap(&[112205, 117400, 112267], state);
    let powerful = clap(&[112205, 117400, 119112], state);
    assert_eq!(normal.cooldown_ms, 4800);
    assert_eq!(frenzied.cooldown_ms, 4173); // trunc(6000 * 0.8 / 1.15)
    assert_eq!(powerful.cooldown_ms, 4800);
    close(normal.damage, 2.3568 * 1600. * 1.22 * 1.08 * 1.14 * 1.25);
    close(frenzied.damage, normal.damage);
    close(powerful.damage / normal.damage, 1.35 / 1.14);
    close(
        powerful.lightning.damage / normal.lightning.damage,
        1.35 / 1.14,
    );
    let storm = clap(
        &[112205, 117400, 112267, 112285, 136070, 117389],
        ThunderState {
            avatar: true,
            ..state
        },
    );
    assert_eq!((storm.base_cooldown_ms, storm.cooldown_ms), (3000, 2086));
    close(storm.damage / normal.damage, 1.20 * 1.50);
    close(storm.lightning.damage / normal.lightning.damage, 1.20);
    close(storm.lightning.chance, 0.25 * 1.30 * 1.30);
}

#[test]
fn thorim_is_once_per_raging_blow_and_exempt_from_recklessness_rage() {
    let f = fury(&[117400, 118834, 117413, 112281]);
    let state = ThunderState {
        recklessness: true,
        ..Default::default()
    };
    // The RB law does not require Thunder Clap to be learned.
    let bolt = f
        .lightning_strikes(&stats(), WEAPONS, CriticalDamage::default(), state)
        .unwrap();
    assert_eq!(bolt.chance, 0.25);
    assert_eq!(bolt.raging_blow_multiplier, 1.25);
    assert_eq!(bolt.rage.points(), 3.);
    close(
        bolt.damage,
        1600. * 1.551 * 1.22 * 1.33 * 1.05 * 1.08 * 1.45,
    );
    let tc = clap(&[112205, 117400, 118834, 117413, 112281], state);
    assert_eq!(tc.lightning.damage, bolt.damage);
    assert_eq!(tc.rage.points(), 12.);
    assert_eq!(tc.lightning.rage.points(), 3.);
}

#[test]
fn secondary_proc_chances_are_conditional_on_the_bolt() {
    let entries = [112205, 117400, 117389, 117402, 117404, 112285];
    let bolt = clap(&entries, ThunderState::default()).lightning;
    close(bolt.chance, 0.325);
    close(bolt.burst_chance, 0.15);
    close(bolt.avatar_chance, 0.10);
    assert_eq!(bolt.raging_blow_multiplier, 1.);
    let active = clap(
        &entries,
        ThunderState {
            avatar: true,
            burst_on_cooldown: true,
            ..Default::default()
        },
    );
    close(active.lightning.chance, 0.4225);
    assert_eq!(active.cooldown_ms, 4800);
    assert_eq!(
        (
            active.lightning.burst_chance,
            active.lightning.avatar_chance
        ),
        (0., 0.)
    );
}

#[test]
fn invalid_inputs_are_not_silently_treated_as_an_unmodified_cast() {
    let check = |entries: &[u32], input, weapons, state| {
        fury(entries)
            .thunder_clap(&input, weapons, CriticalDamage::default(), state)
            .unwrap_err()
    };
    let default = ThunderState::default();
    assert_eq!(check(&[], stats(), WEAPONS, default), Error::Entry);
    assert_eq!(check(&[112205], stats(), [0., 100.], default), Error::Stats);
    assert_eq!(
        check(&[112205], stats(), [f64::MAX, 100.], default),
        Error::Overflow
    );
    assert_eq!(
        check(
            &[112205],
            Precombat {
                attack_haste: f64::NAN,
                ..stats()
            },
            WEAPONS,
            default
        ),
        Error::Stats
    );
    assert_eq!(
        check(
            &[112205],
            stats(),
            WEAPONS,
            ThunderState {
                avatar: true,
                ..default
            }
        ),
        Error::Entry
    );
    assert!(Fury::new(&[(118834, 1), (117389, 1)]).is_err());
}
