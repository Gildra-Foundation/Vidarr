//! Independent millisecond clocks for a simultaneous expiry and Frenzy grant.
use super::super::super::super::tests::candidate;
use super::*;
use crate::{
    fury::{equipped::ItemStats, rotation::hybrid::Pull, Fury},
    stock::Weapon,
};

const MS: u64 = 3000;

fn model(thane: bool, ratings: [f64; 4], periods: [u32; 2]) -> Horizon {
    let mut ids = vec![
        (112261, 1),
        (112265, 1),
        (112277, 1),
        (112224, 2),
        (112259, 1),
        (112275, 1),
        (136449, 1),
    ];
    if thane {
        ids.extend([(117400, 1), (117402, 1), (117404, 1)]);
    } else {
        ids.push((117411, 1));
    }
    let build = Fury::new(&ids).unwrap();
    let mut input = candidate(&build);
    let gear = [ItemStats {
        ratings,
        ..Default::default()
    }];
    input.items = &gear;
    let hands = periods.map(|t| Weapon {
        speed: f64::from(t) / 1000.,
        ..*input.weapons[0]
    });
    input.weapons = [&hands[0], &hands[1]];
    let mut h = if thane {
        Horizon::prepare_thane_variable_pull(&[input], Pull::default(), 1)
    } else {
        Horizon::prepare_slayer_variable_pull(&[input], Pull::default(), 1)
    }
    .unwrap()
    .pop()
    .unwrap();
    h.set_variable_timing(SlayerTiming::M70).unwrap();
    h
}

fn check(h: &Horizon, expiration: Trigger, remaining: [u64; 2], bt: u64) {
    let law = h.variable.as_ref().unwrap();
    let view = law.view(h, Health::new(4_000_000).unwrap()).unwrap();
    let dt = u64::from(law.timing.frenzy_ms);
    let mut x = Point {
        hands: remaining.map(|t| (t + dt) * MS),
        frenzy_pending: dt * MS,
        ..Default::default()
    };
    x.s.bt = (bt + dt) * MS;
    let duration = match expiration {
        Trigger::WhiteCrit => law.speed.wild_ms,
        Trigger::BlowReset => law.speed.surge_ms,
        Trigger::FourthRampageHit => law.speed.frenzy_ms,
        _ => unreachable!(),
    };
    law.speed.grant(&mut x.speed, expiration).unwrap();
    x.speed.advance((duration - dt) * MS);
    let initial = law.speed(&x);
    let mut fresh = Point::default();
    let middle = law.speed(&fresh);
    law.speed
        .grant(&mut fresh.speed, Trigger::FourthRampageHit)
        .unwrap();
    let final_speed = law.speed(&fresh);
    let mut expected = remaining.map(|ms| ms as f64);
    let mut cooldown = bt as f64;
    // Existing events keep their sequence number until actually moved.
    let mut assigned = [0, 1];
    let mut next = 2;
    for (old, new) in [(initial, middle), (middle, final_speed)] {
        if old.swing_time != new.swing_time {
            for i in [0, 1] {
                let t = ((expected[i] * new.swing_time).floor() / old.swing_time).floor();
                if t != expected[i] {
                    assigned[i] = next;
                    next += 1;
                    expected[i] = t;
                }
            }
        }
        if old.attack_haste != new.attack_haste {
            cooldown = (cooldown * (new.attack_haste / old.attack_haste)).floor();
        }
    }
    view.advance(&mut x, &mut Reward::default(), initial, dt * MS)
        .unwrap();
    assert_eq!(
        x.hands,
        expected.map(|t| t as u64 * MS),
        "{expiration:?} {remaining:?}"
    );
    assert_eq!(
        x.off_first,
        expected[0] == expected[1] && assigned[1] < assigned[0]
    );
    assert_eq!(x.s.bt, cooldown as u64 * MS);
    assert_eq!(x.speed, fresh.speed);
    assert_eq!(x.frenzy_pending, 0);
}

#[test]
fn wild_expiry_and_frenzy_keep_both_rounding_steps() {
    let h = model(false, [550.; 4], [3600, 2600]);
    for left in 0..=32 {
        check(&h, Trigger::WhiteCrit, [left, 755], 1487);
    }
}

#[test]
fn replacing_a_frenzy_stack_can_change_the_cooldown_without_changing_net_haste() {
    let h = model(true, [550.; 4], [2600, 3600]);
    for left in 1..=64 {
        check(&h, Trigger::FourthRampageHit, [0; 2], left);
    }
}

#[test]
fn both_hero_paths_retime_each_running_hand_once_per_transition() {
    let mut seed = 0x37a6401_u64;
    let mut draw = |n: u32| {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        (seed >> 32) as u32 % n
    };
    for thane in [false, true] {
        for _ in 0..8 {
            let periods = [1600 + draw(2401), 1600 + draw(2401)];
            let h = model(
                thane,
                [550., 500. + f64::from(draw(550)), 550., 550.],
                periods,
            );
            for expiration in [
                Trigger::WhiteCrit,
                Trigger::BlowReset,
                Trigger::FourthRampageHit,
            ] {
                for _ in 0..32 {
                    check(
                        &h,
                        expiration,
                        periods.map(|t| u64::from(draw(t / 2))),
                        u64::from(draw(1501)),
                    );
                }
                check(&h, expiration, [1, 0], 0);
                check(&h, expiration, [0, 1], 0);
            }
        }
    }
}

#[test]
fn a_blow_reset_after_paired_crits_retains_both_swing_fractions_and_older_debt() {
    for periods in [[3600, 2600], [2600, 3600]] {
        let h = model(false, [550.; 4], periods);
        let law = h.variable.as_ref().unwrap();
        let view = law.view(&h, Health::new(4_000_000).unwrap()).unwrap();
        for off_first in [false, true] {
            let x = Point {
                off_first,
                ..Default::default()
            };
            let single = |hand| {
                law.white(&x, hand)
                    .edges()
                    .iter()
                    .filter(|e| e.trigger)
                    .map(|e| e.probability)
                    .sum::<f64>()
            };
            let crit = 1. - (1. - single(0)) * (1. - single(1));
            let reset = view.model(&x).strikes.refund[0];
            assert!(crit > 0. && crit < 1. && reset > 0. && reset < 1.);
            let mut observed = [[0.; 2]; 2];
            for (e, p, late) in law.contacts(&x, 2, &mut None) {
                let mut lane = Lane::new(x);
                law.contact(&mut lane.x, law.speed(&x), e.trigger, late)
                    .unwrap();
                lane.x.s.debt = 937 * MS;
                let old = law.speed(&lane.x);
                let before = lane.x.hands;
                view.strike(&mut lane, Action::RagingBlow, false, &mut None, |l, _| {
                    let y = &l.x;
                    let wild = y.speed.active(Active::default()).wild_strikes;
                    assert_eq!(wild, e.trigger);
                    let refunded = y.s.debt == 937 * MS;
                    assert_eq!(y.speed.buffs().surge_of_adrenaline, refunded);
                    let new = law.speed(y);
                    assert_eq!(new.attack_haste, old.attack_haste);
                    if refunded {
                        assert!(new.swing_time < old.swing_time);
                        assert_eq!(
                            y.hands,
                            before.map(|t| (((t / MS) as f64 * new.swing_time).floor()
                                / old.swing_time)
                                .floor() as u64
                                * MS)
                        );
                    } else {
                        assert_eq!(y.hands, before);
                        assert_eq!(y.s.debt, 937 * MS + law.timing.cooldown(law.recharge, old));
                    }
                    observed[usize::from(wild)][usize::from(refunded)] += p * l.p;
                    Ok(())
                })
                .unwrap();
            }
            for (i, p) in [1. - crit, crit].into_iter().enumerate() {
                for (j, q) in [1. - reset, reset].into_iter().enumerate() {
                    assert!((observed[i][j] - p * q).abs() < 1e-12);
                }
            }
        }
    }
}
