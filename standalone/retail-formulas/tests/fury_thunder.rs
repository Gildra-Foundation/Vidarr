use retail_formulas::{
    critical::CriticalDamage,
    fury::{
        equipped::Precombat,
        thunder::{ThunderClap, ThunderState},
        Fury,
    },
    Error,
};
use std::io::{BufRead, BufReader};

// 1000 AP plus trunc(6 * 100.16) from the main hand.
// The off hand validates Dual Wield but adds no AP to these two attacks.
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

fn clap(entries: &[u32], state: ThunderState) -> ThunderClap {
    fury(entries)
        .thunder_clap(&stats(), WEAPONS, CriticalDamage::default(), state)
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
    let bolt = rows
        .find(|line| line.starts_with(r#"{"id":435791,"#))
        .unwrap();
    assert!(bolt.contains(r#""School":["Nature"]"#));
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
