//! An absolute-deadline oracle for one fixed Thane control. No periodic
//! code, damage helpers or observations from a simulator enter the oracle.
use super::super::super::tests::candidate;
use super::super::{Action, Health, Horizon, Point, Reward, SlayerTiming, View};
use crate::fury::{equipped::ItemStats, rotation::hybrid::Pull, Fury};

const SECOND: u64 = 3_000_000;
const PERIOD: u64 = 2 * SECOND;

fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 1e-10 * b.abs().max(1.), "{a} vs {b}");
}

fn control(borne: bool) -> Horizon {
    let entries = [
        112261, 112265, 112277, 117400, 112268, 119112, 112281, 112285, 119139, 112271,
    ]
    .into_iter()
    .chain(borne.then_some(112270))
    .map(|t| (t, 1))
    .collect::<Vec<_>>();
    let build = Fury::new(&entries).unwrap();
    let mut input = candidate(&build);
    let stats = [ItemStats {
        strength: 1300.,
        ratings: [600., 1000., 1000., 100.],
        ..Default::default()
    }];
    input.items = &stats;
    let mut model = Horizon::prepare_thane_variable_pull(&[input], Pull::default(), 1)
        .unwrap()
        .pop()
        .unwrap();
    model.set_variable_timing(SlayerTiming::M70).unwrap();
    model
}

fn frame(h: &Horizon, us: u64) -> View<'_> {
    h.variable
        .as_ref()
        .unwrap()
        .view(h, Health::new(us).unwrap())
        .unwrap()
}

// Main-hand AP = base 620 + 1300 strength + 6 * 100 weapon DPS.
// M70 385042, 137050, 1265406, 76856, 184362, 107574, 1719.
fn tick(mask: usize, borne: bool) -> f64 {
    let mut amount = 2520. * 0.405 * 1.22 * (1. + 100. / 5400.);
    if borne {
        amount *= 1.2;
    }
    if mask & 1 != 0 {
        amount *= 1. + 0.014 * (8. + 1000. / 46. + 15.);
    }
    if mask & 4 != 0 {
        amount *= 1.2;
    }
    amount * (1. + 0.05 + 600. / 4600. + if mask & 2 != 0 { 0.20 } else { 0. })
}

#[test]
fn three_expirations_change_only_ticks_strictly_inside_their_windows() {
    for borne in [false, true] {
        let h = control(borne);
        let v = frame(&h, 8_000_000);
        // Wait on a pending cooldown so that unrelated impacts cannot
        // change the auras under test. Exercise the real segment splitter.
        for t in [PERIOD, 2 * PERIOD, 3 * PERIOD] {
            for i in 0_u64..27 {
                let edge = |k: u64| t - 1 + (i / k) % 3;
                let [enrage, reck, avatar] = [edge(1), edge(3), edge(9)];
                let mut x = Point {
                    reck,
                    queued: Some(Action::Recklessness),
                    cooldown: 9 * SECOND,
                    hands: [20 * SECOND; 2],
                    ..Default::default()
                };
                x.s.enrage = enrage.div_ceil(3);
                x.s.enrage_pad = (3 * x.s.enrage - enrage) as u8;
                x.s.storm.0 = avatar as u32;
                x.dots
                    .apply(
                        None,
                        v.model(&x),
                        Action::Bloodthirst,
                        true,
                        1.,
                        &mut Reward::default(),
                    )
                    .unwrap();
                let mut totals = [0.; 8];
                for at in [PERIOD, 2 * PERIOD, 3 * PERIOD] {
                    let mask = usize::from(enrage > at)
                        + 2 * usize::from(reck > at)
                        + 4 * usize::from(avatar > at);
                    totals[mask] += 1.;
                }
                let expected = totals
                    .iter()
                    .enumerate()
                    .map(|(i, w)| w * tick(i, borne))
                    .sum();
                let mut probability = 0.;
                v.row(x, &mut None, |y, p, r| {
                    probability += p;
                    assert_eq!(y.elapsed, 8 * SECOND);
                    assert_eq!(y.dots.gushing, Default::default());
                    close(r.gushing, expected);
                    close(r.damage, expected);
                    #[cfg(feature = "slayer-audit")]
                    assert_eq!(r.audit.gushing_ticks[0], totals);
                    Ok(())
                })
                .unwrap();
                close(probability, 1.);
            }
        }
    }
}

#[test]
fn generated_refreshes_keep_deadlines_and_only_an_expiration_pays_a_fraction() {
    let mut seed = 0x218b0312_u64;
    let mut next = || {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        seed >> 24
    };
    let mut partials = 0;
    for borne in [false, true] {
        let h = control(borne);
        let v = frame(&h, 120_000_000);
        for _ in 0..128 {
            let mut dots = super::Dots::default();
            let mut now = 0;
            let mut deadline = 0;
            let mut last = 0;
            let mut scheduled = 0;
            for step in 0..32 {
                let action = if next() % 2 == 0 {
                    Action::Bloodthirst
                } else {
                    Action::Bloodbath
                };
                let crit = next() % 3 > 0;
                let mask = (next() % 8) as usize;
                let mut x = Point {
                    reck: if mask & 2 == 0 { 0 } else { SECOND },
                    ..Default::default()
                };
                x.s.storm.0 = if mask & 4 == 0 { 0 } else { SECOND as u32 };
                let model = v.model(&x);
                let mut r = Reward::default();
                dots.apply(None, model, action, crit, 0.61, &mut r).unwrap();
                assert_eq!(r.gushing_applications, f64::from(crit));
                if crit {
                    if deadline <= now {
                        last = now;
                        scheduled = now + PERIOD;
                    }
                    deadline = now + 6 * SECOND + deadline.saturating_sub(now).min(5_400_000);
                }
                let end = if step == 31 {
                    now + 8 * SECOND
                } else {
                    now + 1 + next() % (4 * SECOND)
                };
                let mut weight = 0.;
                if deadline > now {
                    while scheduled <= end.min(deadline) {
                        weight += 1.;
                        last = scheduled;
                        scheduled += PERIOD;
                    }
                    if deadline <= end && last < deadline {
                        partials += 1;
                        weight += (deadline - last) as f64 / PERIOD as f64;
                    }
                }
                dots.advance(
                    None,
                    model,
                    0,
                    mask & 2 != 0,
                    mask & 1 != 0,
                    if borne { 1.2 } else { 1. },
                    1.,
                    0.74,
                    end - now,
                    &mut r,
                )
                .unwrap();
                close(r.gushing, weight * tick(mask, borne));
                close(r.damage, 0.);
                #[cfg(feature = "slayer-audit")]
                close(r.audit.gushing_ticks[0][mask], weight);
                now = end;
            }
            assert_eq!(dots.gushing, Default::default());
        }
    }
    assert!(partials > 128);
}

#[test]
fn same_critical_contact_grants_rage_only_when_ready_and_always_starts_a_wound() {
    let h = control(true);
    let v = frame(&h, 100_000);
    for bath in [false, true] {
        for locked in [0, 1, 300_000, 1_500_000] {
            let mut x = Point {
                queued: Some(if bath {
                    Action::Bloodbath
                } else {
                    Action::Bloodthirst
                }),
                reck: if bath { SECOND } else { 0 },
                cold: locked,
                hands: [10 * SECOND; 2],
                ..Default::default()
            };
            x.s.fresh_meat = true;
            let mut mass = [0.; 2];
            v.row(x, &mut None, |y, p, r| {
                let crit = y.dots.gushing.left > 0;
                mass[usize::from(crit)] += p;
                assert_eq!(r.gushing_applications, f64::from(crit));
                assert_eq!(r.gushing, 0.);
                let gain = crit && locked == 0;
                let expected = if gain { 1_500_000 } else { locked };
                assert_eq!(y.cold, expected.saturating_sub(300_000));
                close(
                    y.s.rage.points(),
                    v.model(&x).bt_gain.points()
                        + if gain {
                            if bath {
                                6.
                            } else {
                                4.
                            }
                        } else {
                            0.
                        },
                );
                Ok(())
            })
            .unwrap();
            close(mass.iter().sum(), 1.);
            close(mass[1], v.model(&x).strikes.bt_crit);
            assert!(mass[0] > 0. && mass[1] > 0.);
        }
    }
}

#[test]
fn exact_and_sampled_manual_cooldowns_preserve_the_same_tick_law() {
    for borne in [false, true] {
        let h = control(borne);
        let duration = 6_000_000;
        let exact = h.exact(duration, 50_000).unwrap();
        let estimates = Horizon::compare(std::slice::from_ref(&h), duration, 62571, 256, 2)
            .unwrap()
            .0;
        for f in [exact, estimates[0]] {
            assert!(f.gushing_dps > 0. && f.gushing_applications > 0.);
            close(f.avatar_casts, 1.);
            close(f.reck_casts, 1.);
            #[cfg(feature = "slayer-audit")]
            {
                let cells = f.slayer_audit.gushing_ticks;
                assert_eq!(&cells[1..], &[[0.; 8]; 10]);
                let row = cells[0];
                assert_eq!(&row[..6], &[0.; 6]);
                let amount = row[6] * tick(6, borne) + row[7] * tick(7, borne);
                close(f.gushing_dps, amount / 6.);
                assert!(row[6] + row[7] <= 3. * f.gushing_applications + 1e-10);
            }
        }
        let sampled = estimates[0];
        assert!((sampled.dps - exact.dps).abs() <= 5. * sampled.standard_error);
    }
}
