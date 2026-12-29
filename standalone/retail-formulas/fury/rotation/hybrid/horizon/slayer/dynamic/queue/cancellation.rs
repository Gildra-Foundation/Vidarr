//! An invalid queued replacement costs exactly one new polling interval.
//! These checks start at the queue boundary, without any unrelated casts.
use super::super::{
    tests::{model, thane},
    Health, SlayerTiming, Ticket,
};
use super::*;

fn pending(a: Action) -> Point {
    Point {
        queued: Some(a),
        cooldown: 5_000 * MS,
        hands: [2_000 * MS, 3_000 * MS],
        ..Default::default()
    }
}

#[test]
fn expiry_during_the_queue_uses_one_poll_only_after_the_original_deadline() {
    let mut h = model(&[112281, 119139]);
    h.set_slayer_timing(SlayerTiming::M70).unwrap();
    let v = h
        .variable
        .as_ref()
        .unwrap()
        .view(&h, Health::new(9_000_000).unwrap())
        .unwrap();
    let mut seed = 625_879_u64;
    for _ in 0..96 {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        let wait = 2 + (seed >> 24) % (250 * MS - 1);
        for expiry in [wait - 1, wait, wait + 1] {
            let mut x = pending(Action::Bloodbath);
            x.s.bt = wait;
            x.reck = expiry;
            assert!(v.valid(&x, Action::Bloodbath));
            let mut mass = 0.;
            let mut paths = 0;
            v.row(x, &mut None, |y, p, r| {
                paths += 1;
                mass += p;
                assert_eq!(y.queued, Some(Action::Bloodbath));
                assert_eq!(y.elapsed, wait);
                assert_eq!(r.damage, 0.);
                if expiry > wait {
                    let mut ready = y;
                    assert_eq!(
                        v.decide(&mut ready, &mut Reward::default())?.0,
                        Some(Action::Bloodbath)
                    );
                } else {
                    let mut prob = 0.;
                    let mut mean = 0.;
                    v.row(y, &mut None, |z, q, part| {
                        assert_eq!(z.queued, None);
                        assert_eq!(part.damage, 0.);
                        prob += q;
                        mean += q * (z.elapsed - wait) as f64 / MS as f64;
                        Ok(())
                    })?;
                    assert!((prob - 1.).abs() < 1e-12);
                    assert!((mean - 99.5).abs() < 1e-9, "first retry mean {mean}");
                }
                Ok(())
            })
            .unwrap();
            assert!((mass - 1.).abs() < 1e-12);
            assert_eq!(paths, 1);
        }
    }
}

#[test]
fn each_invalid_replacement_or_execute_uses_the_unconditional_rounded_normal() {
    // floor(N(100,10²)) ms. Cuts at -1, 0, +1 standard deviations avoid
    // using the production CDF, and the unreachable tails cost < 1e-20.
    for mut h in [model(&[112281, 119139]), thane(&[112281, 119139])] {
        h.set_variable_timing(SlayerTiming::M70).unwrap();
        let v = h
            .variable
            .as_ref()
            .unwrap()
            .view(&h, Health::new(9_000_000).unwrap())
            .unwrap();
        for a in [Action::Bloodbath, Action::CrushingBlow, Action::Execute] {
            let x = pending(a);
            let mut cdf = [0.; 3];
            let mut mass = 0.;
            let mut variance = 0.;
            v.row(x, &mut None, |y, p, r| {
                assert_eq!(r.damage, 0.);
                assert_eq!(y.queued, None);
                assert_eq!(y.elapsed % MS, 0);
                assert_eq!(y.cooldown, y.hands[0] + 3000 * MS);
                let t = y.elapsed / MS;
                assert!((1..=200).contains(&t));
                mass += p;
                variance += p * (t as f64 - 99.5).powi(2);
                for (prob, threshold) in cdf.iter_mut().zip([90, 100, 110]) {
                    if t < threshold {
                        *prob += p
                    }
                }
                Ok(())
            })
            .unwrap();
            assert!((mass - 1.).abs() < 1e-12);
            for (p, expected) in cdf
                .into_iter()
                .zip([0.15865525393145707, 0.5, 0.8413447460685429])
            {
                assert!((p - expected).abs() < 1e-10, "{a:?}: {p} vs {expected}");
            }
            assert!((variance - 100. - 1. / 12.).abs() < 1e-8);
            for (u, t) in [(0.03, 81), (0.25, 93), (0.75, 106), (0.97, 118)] {
                let mut n = 0;
                v.row(x, &mut Some(Ticket(u)), |y, p, _| {
                    assert_eq!(y.elapsed, t * MS);
                    assert_eq!(p, 1.);
                    n += 1;
                    Ok(())
                })
                .unwrap();
                assert_eq!(n, 1);
            }
        }
    }
}

#[test]
fn first_poll_keeps_its_white_contact_and_clips_at_the_terminal_boundary() {
    let mut h = model(&[112281, 119139]);
    h.set_slayer_timing(SlayerTiming::M70).unwrap();
    let v = h
        .variable
        .as_ref()
        .unwrap()
        .view(&h, Health::new(100_000).unwrap())
        .unwrap();
    let mut x = pending(Action::Bloodbath);
    x.hands[0] = 100 * MS;
    let white = v.law.white(&x, 0).damage * v.model(&x).physical;
    let (mut mass, mut terminal, mut amount) = (0., 0., 0.);
    v.row(x, &mut None, |y, p, r| {
        assert!(y.elapsed <= 100 * MS);
        mass += p;
        if y.elapsed == 100 * MS {
            terminal += p;
            assert_eq!(r.final_damage, r.damage);
        } else {
            assert_eq!(r.damage, 0.);
        }
        amount += p * r.damage;
        Ok(())
    })
    .unwrap();
    assert!((mass - 1.).abs() < 1e-12);
    assert!((terminal - 0.5).abs() < 1e-10);
    assert!((amount / white - 0.5).abs() < 1e-10);
}

#[test]
fn deterministic_policies_never_split_an_invalidated_action() {
    let mut h = model(&[]);
    for (poll, expected) in [
        (SlayerPoll::AtDeadline, 1),
        (SlayerPoll::FixedMs(43), 43),
        (SlayerPoll::FixedMs(0), 1),
    ] {
        h.set_slayer_timing(SlayerTiming {
            poll,
            ..SlayerTiming::M70
        })
        .unwrap();
        let v = h
            .variable
            .as_ref()
            .unwrap()
            .view(&h, Health::new(5_000_000).unwrap())
            .unwrap();
        let mut n = 0;
        v.row(pending(Action::Bloodbath), &mut None, |y, p, _| {
            assert_eq!(p, 1.);
            assert_eq!(y.elapsed, expected * MS);
            n += 1;
            Ok(())
        })
        .unwrap();
        assert_eq!(n, 1);
    }
}
