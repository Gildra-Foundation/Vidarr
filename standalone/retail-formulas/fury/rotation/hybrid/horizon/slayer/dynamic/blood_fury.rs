//! An unplated actor with no strength-changing auras can substitute one
//! point of strength for one point of flat attack power. That provides a
//! second path to each expected damage value, including delayed contacts.
use super::super::tests::{build, candidate};
use super::*;
use crate::fury::{equipped::ItemStats, rotation::hybrid::Pull, Fury};

const SEC: u64 = 3_000_000;
fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-9 * b.abs().max(1.), "{a} vs {b}");
}

fn prepare(thane: bool, b: &Fury, ap: f64, pull: Pull) -> Vec<Horizon> {
    let item = |strength| {
        [ItemStats {
            strength,
            ..Default::default()
        }]
    };
    let regular = item(3.);
    let powered = item(3. + ap);
    let mut orc = candidate(b);
    orc.race = "orc";
    let pandaren = candidate(b);
    let base = Candidate {
        items: &regular,
        ..pandaren
    };
    let active = Candidate {
        items: &powered,
        ..pandaren
    };
    let cases = [base, orc, active, orc];
    if thane {
        Horizon::prepare_thane_variable_pull(&cases, pull, 2)
    } else {
        assert!(Horizon::prepare_slayer_pull(&[orc], pull, 1).is_err());
        Horizon::prepare_slayer_variable_pull(&cases, pull, 2)
    }
    .unwrap()
}

#[test]
fn charge_and_instant_contacts_precede_power_then_all_damage_reads_active_ap() {
    for thane in [true, false] {
        let ids: &[_] = if thane {
            &[112261, 112265, 112277, 117400, 117402, 117404, 112281]
        } else {
            &[112261, 112265, 112277, 117411, 112281]
        };
        for (level, ap) in [(81, 52.), (90, 168.)] {
            let b =
                Fury::at_level(&ids.iter().map(|&id| (id, 1)).collect::<Vec<_>>(), level).unwrap();
            for off_hand_us in [0, 800000] {
                let models = prepare(
                    thane,
                    &b,
                    ap,
                    Pull {
                        charge: true,
                        off_hand_us,
                    },
                );
                let [base, orc, active, duplicate] = &models[..] else {
                    unreachable!()
                };
                assert!(orc.share(base).is_none());
                assert_eq!(orc.share(duplicate), Some(1.));
                assert_eq!(orc.opening, base.opening);
                assert!(active.opening > base.opening);
                let d = 2_100_000;
                let x = orc.exact(d, 150000).unwrap();
                let y = active.exact(d, 150000).unwrap();
                close(x.racial_casts, 1.);
                close(x.racial_seconds, 2.1);
                close(x.dps * 2.1 - orc.opening, y.dps * 2.1 - active.opening);
                close(x.slayer_dps, y.slayer_dps);
                close(x.lightning_dps, y.lightning_dps);
                let a = Horizon::compare(&models, 14_000_000, 68001, 16, 2)
                    .unwrap()
                    .0;
                close(
                    a[1].dps * 14. - orc.opening,
                    a[2].dps * 14. - active.opening,
                );
                assert_eq!(a[1], a[3]);
            }
        }
    }
}

fn activate(h: &Horizon) -> (View<'_>, Point) {
    let law = h.variable.as_ref().unwrap();
    let v = law.view(h, Health::new(220_000_000).unwrap()).unwrap();
    let mut x = Point {
        hands: [4 * SEC, 5 * SEC],
        ..Default::default()
    };
    let mut r = Reward::default();
    let before = law.speed(&x);
    assert_eq!(v.racial(&mut x, &mut r, 0).unwrap(), None);
    assert_eq!(r.racial_casts, 1.);
    assert_eq!(before.attack_haste, law.speed(&x).attack_haste);
    assert_eq!(x.hands, [4 * SEC, 5 * SEC]);
    (v, x)
}

#[test]
fn both_hands_and_slayer_use_the_half_open_interval() {
    let b = build(&[137472, 112281, 119139]);
    let models = prepare(false, &b, 168., Pull::default());
    let (v, mut x) = activate(&models[1]);
    let mut seed = 0x6802u64;
    for i in 0..2048 {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        let mut y = x;
        let dt = match i {
            0 => 15 * SEC - 1,
            1 => 15 * SEC,
            2 => 0,
            _ => seed % (32 * SEC),
        };
        y.racial.advance(dt);
        y.reck = (seed & 1) * SEC;
        let reference = &models[if dt < 15 * SEC { 2 } else { 0 }];
        let law = reference.variable.as_ref().unwrap();
        let other = law.view(reference, v.hp).unwrap();
        for hand in 0..3 {
            close(v.law.white(&y, hand).damage, law.white(&y, hand).damage);
        }
        let a = v.terms(&y).unwrap();
        let b = other.terms(&y).unwrap();
        close(a.strike[0].damage, b.strike[0].damage);
        close(a.rend.unwrap().damage[0], b.rend.unwrap().damage[0]);
        close(
            v.model(&y).rampage.damage[0],
            other.model(&y).rampage.damage[0],
        );
        close(
            v.phases(&y).snapshot(y.reck > 0, false).rampage.damage[0],
            other.model(&y).rampage.damage[0],
        );
    }
    let mut r = Reward::default();
    x.racial.advance(120 * SEC - 1);
    assert_eq!(v.racial(&mut x, &mut r, 0).unwrap(), None);
    assert_eq!(r.racial_casts, 0.);
    x.racial.advance(1);
    assert_eq!(v.racial(&mut x, &mut r, 0).unwrap(), None);
    assert_eq!(r.racial_casts, 1.);
}

#[test]
fn rend_tick_exactly_at_expiry_uses_unbuffed_ap() {
    let b = build(&[137472]);
    let models = prepare(false, &b, 168., Pull::default());
    let (v, x) = activate(&models[1]);
    for left in [3 * SEC - 1, 3 * SEC, 3 * SEC + 1] {
        let mut y = x;
        y.racial.advance(15 * SEC - left);
        y.queued = Some(Action::Bloodthirst);
        y.s.bt = 3 * SEC + 10;
        y.dots
            .apply(
                v.slayer_at(&y),
                v.model(&y),
                Action::Whirlwind,
                false,
                1.,
                &mut Reward::default(),
            )
            .unwrap();
        let reference = &models[if left > 3 * SEC { 2 } else { 0 }];
        let expected = reference.slayer.as_ref().unwrap().levels[0]
            .rend
            .unwrap()
            .damage[0];
        let mut mass = 0.;
        v.row(y, &mut None, |_, p, r| {
            close(r.rend, expected);
            mass += p;
            Ok(())
        })
        .unwrap();
        close(mass, 1.);
    }
}

#[test]
fn one_hundred_twenty_second_reuse_is_independent_of_recklessness_and_worker_order() {
    let b = build(&[]);
    let models = prepare(false, &b, 168., Pull::default());
    let run = |n| {
        Horizon::compare(&models, 145_000_000, 681234, 32, n)
            .unwrap()
            .0
    };
    let out = run(4);
    assert_eq!(out, run(1));
    assert_eq!(out[1], out[3]);
    assert_eq!(out[1].racial_casts, 2.);
    close(out[1].racial_seconds, 30.);
    assert_eq!(out[1].reck_casts, 0.);
    assert!(out[0].dps < out[1].dps && out[1].dps < out[2].dps);
    assert_eq!(out[1].decisions, out[0].decisions);
    assert_eq!(out[1].decisions, out[2].decisions);
}
