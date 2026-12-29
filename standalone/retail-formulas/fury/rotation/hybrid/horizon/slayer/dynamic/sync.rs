//! Resolve both single-hand tables independently, in scheduled order.
use super::{tests::model, *};
use std::collections::BTreeMap;

const MS: u64 = 3000;
type Key = ([u64; 2], Rage, bool);
type Outcomes = BTreeMap<Key, f64>;

fn key(x: &Point) -> Key {
    (
        x.hands,
        x.s.rage,
        x.speed.active(Active::default()).wild_strikes,
    )
}

fn expected(law: &Law, off_first: bool) -> Outcomes {
    let x = Point::default();
    let mut hot = x;
    law.speed.grant(&mut hot.speed, Trigger::WhiteCrit).unwrap();
    let old = law.speed(&x).swing_time;
    let new = law.speed(&hot).swing_time;
    let first = usize::from(off_first);
    let mut result = Outcomes::new();
    for a in law.white(&x, first).edges() {
        for b in law.white(&x, 1 - first).edges() {
            let proc = a.trigger || b.trigger;
            let mut hands = law
                .periods
                .map(|t| (t * if proc { new } else { old }).round() as u64 * MS);
            if !a.trigger && b.trigger {
                let started = (law.periods[first] * old).round();
                hands[first] = ((started * new).floor() / old).floor() as u64 * MS;
            }
            let rage = Rage::from_points(a.rage.points() + b.rage.points()).unwrap();
            *result.entry((hands, rage, proc)).or_default() += a.probability * b.probability;
        }
    }
    result
}

fn verify(got: Outcomes, want: Outcomes) {
    assert!((got.values().sum::<f64>() - 1.).abs() < 1e-12);
    assert_eq!(got.len(), want.len(), "{got:?} expected {want:?}");
    for (state, p) in want {
        assert!((got[&state] - p).abs() < 1e-12, "{state:?}");
    }
}

#[test]
fn opening_tracks_the_already_running_main_hand_on_an_off_hand_crit() {
    let mut h = model(&[112224]);
    h.set_slayer_timing(SlayerTiming::M70).unwrap();
    h.variable.as_mut().unwrap().periods = [3601., 3601.];
    let law = h.variable.as_ref().unwrap();
    let view = law.view(&h, Health::new(4_000_000).unwrap()).unwrap();
    let mut got = Outcomes::new();
    view.open(0, &mut None, &mut Reward::default(), |x, p| {
        *got.entry(key(&x)).or_default() += p;
    })
    .unwrap();
    verify(got, expected(law, false));
}

#[test]
fn staggered_hands_that_meet_preserve_the_older_swing_until_the_next_rescale() {
    let mut h = model(&[112224]);
    h.set_slayer_timing(SlayerTiming::M70).unwrap();
    let law = h.variable.as_ref().unwrap();
    for main in [true, false] {
        let mut x = Point::default();
        let old = law.speed(&x);
        let full = (law.periods[0] * old.swing_time).round() as u64 * MS;
        x.hands = if main { [0, full] } else { [full, 0] };
        law.repeat(&mut x, old, false).unwrap();
        assert_eq!(x.hands, [full; 2]);
        assert_eq!(x.off_first, main);
        x.hands = [0; 2];
        law.repeat(&mut x, old, false).unwrap();
        assert_eq!(x.hands, [full; 2]);
        assert_eq!(x.off_first, main);
        law.speed.grant(&mut x.speed, Trigger::WhiteCrit).unwrap();
        law.rescale(&mut x, old).unwrap();
        assert!(x.hands[0] < full);
        assert_eq!(x.hands[0], x.hands[1]);
        assert!(!x.off_first);
    }
    let mut x = Point {
        hands: [MS, 0],
        ..Default::default()
    };
    let old = law.speed(&x);
    law.speed.grant(&mut x.speed, Trigger::WhiteCrit).unwrap();
    law.rescale(&mut x, old).unwrap();
    assert_eq!(x.hands, [0; 2]);
    assert!(x.off_first);
}

#[test]
fn simultaneous_contacts_preserve_joint_rage_and_deadlines_for_arbitrary_periods() {
    let mut seed = 0x5193a586_u64;
    let mut ms = || {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        1600. + ((seed >> 32) % 2401) as f64
    };
    for mut h in [model(&[112224]), tests::thane(&[112224])] {
        h.set_slayer_timing(SlayerTiming::M70).unwrap();
        for _ in 0..96 {
            h.variable.as_mut().unwrap().periods = [ms(), ms()];
            let law = h.variable.as_ref().unwrap();
            let view = law.view(&h, Health::new(4_000_000).unwrap()).unwrap();
            for off_first in [false, true] {
                let mut x = Point {
                    hands: [91 * MS; 2],
                    off_first,
                    queued: Some(Action::Bloodthirst),
                    ..Default::default()
                };
                x.s.bt = 91 * MS;
                let mut got = Outcomes::new();
                let damage = law.white(&x, 2).damage * view.model(&x).physical;
                view.row(x, &mut None, |y, p, r| {
                    assert_eq!(y.elapsed, 91 * MS);
                    assert!((r.damage - damage).abs() < 1e-8);
                    *got.entry(key(&y)).or_default() += p;
                    Ok(())
                })
                .unwrap();
                verify(got, expected(law, off_first));
            }
        }
    }
}

#[test]
fn a_single_uniform_ticket_recovers_the_whole_joint_distribution() {
    let mut h = model(&[112224]);
    h.set_slayer_timing(SlayerTiming::M70).unwrap();
    h.variable.as_mut().unwrap().periods = [3601., 3601.];
    let law = h.variable.as_ref().unwrap();
    let view = law.view(&h, Health::new(4_000_000).unwrap()).unwrap();
    let mut got = Outcomes::new();
    // The test tables have 19% miss and 5% crit. All pair masses are
    // integral multiples of 1/10000. Midpoints avoid CDF boundaries.
    for i in 0..10000 {
        let mut ticket = Some(Ticket((i as f64 + 0.5) / 10000.));
        view.open(0, &mut ticket, &mut Reward::default(), |x, p| {
            assert_eq!(p, 1.);
            *got.entry(key(&x)).or_default() += p / 10000.;
        })
        .unwrap();
    }
    verify(got, expected(law, false));
}
