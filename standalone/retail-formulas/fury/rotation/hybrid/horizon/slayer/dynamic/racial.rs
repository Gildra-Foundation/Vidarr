//! A single independent cooldown in thirds of a microsecond. The aura
//! has no extensions, so its remaining time is a function of that clock.
use super::{Failure, Point, Reward, View};
use crate::fury::racial::RacialAction;

const MS: u64 = 3000;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Default)]
pub(super) struct Timer {
    remaining: u32,
    pub queued: bool,
    pub second: bool,
}

impl Timer {
    #[inline]
    pub fn live(self, action: RacialAction) -> u64 {
        if self.remaining == 0 {
            return 0;
        }
        let inactive = (action.cooldown_ms() - action.duration_ms()) * MS;
        u64::from(self.remaining).saturating_sub(inactive)
    }

    pub fn advance(&mut self, dt: u64) {
        self.remaining = u64::from(self.remaining).saturating_sub(dt) as u32;
        // Only Ancestral Call can set this bit. Forget it at the exact
        // expiry to merge otherwise identical successor states.
        if self.second && self.live(RacialAction::AncestralCall) == 0 {
            self.second = false;
        }
    }

    pub fn next(self, action: RacialAction, reck: u64) -> u64 {
        if action == RacialAction::Berserking && reck == 0 {
            return 0;
        }
        self.remaining.into()
    }
}

impl View<'_> {
    // A queued ordinary GCD resolves before the next list scan. A ready
    // zero-GCD spell returns to the common list at this same timestamp.
    pub(super) fn choose_rating(&self, x: &Point) -> bool {
        self.law.racial == RacialAction::AncestralCall
            && x.racial.remaining == 0
            && x.spin.remaining == 0
            && match x.queued {
                None => true,
                Some(super::Action::Recklessness) => x.cooldown == 0,
                Some(super::Action::Avatar) => x.thunder.avatar_cd == 0,
                _ => false,
            }
    }

    /// The common list precedes both hero lists. A zero-GCD Recklessness
    /// allows a new check at the same timestamp. A previously selected
    /// spell keeps its appointment even if the enabling buff then expires.
    pub(super) fn racial(
        &self,
        x: &mut Point,
        r: &mut Reward,
        window: u64,
    ) -> Result<Option<u64>, Failure> {
        let action = self.law.racial;
        if action == RacialAction::None || x.spin.remaining != 0 {
            return Ok(None);
        }
        if !x.racial.queued && action == RacialAction::Berserking && x.reck == 0 {
            return Ok(None);
        }
        let wait = u64::from(x.racial.remaining);
        if wait > window {
            return Ok(None);
        }
        if wait != 0 {
            x.racial.queued = true;
            return Ok(Some(wait));
        }
        let old = self.law.speed(x);
        x.racial.remaining = (action.cooldown_ms() * MS) as u32;
        x.racial.queued = false;
        r.racial_casts += 1.;
        self.law.rescale(x, old)?;
        Ok(None)
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::tests::{build, candidate};
    use super::super::{Action, Health, Horizon, SlayerTiming};
    use super::*;
    use crate::fury::{rotation::hybrid::Pull, Fury};

    fn model(thane: bool, reck: bool) -> Horizon {
        let extra = if reck { &[112281][..] } else { &[] };
        let b = if thane {
            Fury::new(
                &[112261, 112265, 112277, 117400, 117402, 117404]
                    .into_iter()
                    .chain(extra.iter().copied())
                    .map(|id| (id, 1))
                    .collect::<Vec<_>>(),
            )
            .unwrap()
        } else {
            build(extra)
        };
        let mut c = candidate(&b);
        c.race = "troll";
        let mut h = if thane {
            Horizon::prepare_thane_variable_pull(&[c], Pull::default(), 1)
        } else {
            assert!(Horizon::prepare_slayer_pull(&[c], Pull::default(), 1).is_err());
            Horizon::prepare_slayer_variable_pull(&[c], Pull::default(), 1)
        }
        .unwrap()
        .pop()
        .unwrap();
        h.set_variable_timing(SlayerTiming::M70).unwrap();
        h
    }

    #[test]
    fn one_clock_decodes_all_boundaries_and_saturates() {
        let mut seed = 68u64;
        for (action, cd, duration) in [
            (RacialAction::Berserking, 180000, 12000),
            (RacialAction::BloodFury, 120000, 15000),
            (RacialAction::AncestralCall, 120000, 15000),
            (RacialAction::Fireblood, 120000, 8000),
        ] {
            for i in 0..4096 {
                seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
                let elapsed = match i {
                    0 => 0,
                    1 => duration * MS - 1,
                    2 => duration * MS,
                    3 => cd * MS,
                    4 => u64::MAX,
                    _ => seed % (cd * MS + MS),
                };
                let mut timer = Timer {
                    remaining: (cd * MS) as u32,
                    queued: false,
                    second: false,
                };
                timer.advance(elapsed / 2);
                timer.advance(elapsed - elapsed / 2);
                assert_eq!(timer.live(action), (duration * MS).saturating_sub(elapsed));
                assert_eq!(timer.next(action, 1), (cd * MS).saturating_sub(elapsed));
                assert_eq!(
                    timer.next(action, 0),
                    if action != RacialAction::Berserking {
                        timer.next(action, 1)
                    } else {
                        0
                    }
                );
            }
        }
    }

    #[test]
    fn recklessness_unlocks_berserking_before_first_gcd_on_both_trees() {
        for thane in [true, false] {
            let h = model(thane, true);
            let law = h.variable.as_ref().unwrap();
            let v = law.view(&h, Health::new(220_000_000).unwrap()).unwrap();
            let mut x = Point {
                hands: [356 * MS, 512 * MS],
                ..Default::default()
            };
            x.s.bt = 356 * MS;
            let old = law.speed(&x);
            let mut r = Reward::default();
            let (_, dt) = v.decide(&mut x, &mut r).unwrap();
            assert_eq!(r.racial_casts, 1.);
            assert_eq!(r.casts, 1.);
            assert_eq!(x.racial.live(law.racial), 12000 * MS);
            let speed = law.speed(&x);
            assert!((old.attack_haste / speed.attack_haste - 1.10).abs() < 1e-12);
            assert_eq!(dt, 3 * law.timing.gcd_us(speed) + 5 * MS);
            assert_eq!(x.s.bt, 323 * MS);
            assert_eq!(
                x.hands,
                [356., 512.].map(|t| ((t * speed.swing_time).trunc() / old.swing_time) as u64 * MS)
            );
            assert_eq!(v.racial(&mut x, &mut r, 250 * MS).unwrap(), None);
            assert_eq!(r.racial_casts, 1.);
        }
    }

    #[test]
    fn waits_for_deadline_even_when_reck_expires_in_queue() {
        let h = model(false, true);
        let law = h.variable.as_ref().unwrap();
        let v = law.view(&h, Health::new(240_000_000).unwrap()).unwrap();
        let mut x = Point {
            hands: [3000 * MS, 3200 * MS],
            cooldown: 9000 * MS,
            ..Default::default()
        };
        let mut r = Reward::default();
        assert_eq!(v.racial(&mut x, &mut r, 250 * MS).unwrap(), None);
        x.reck = 100 * MS;
        x.spin.remaining = MS;
        assert_eq!(v.racial(&mut x, &mut r, 250 * MS).unwrap(), None);
        assert_eq!(r.racial_casts, 0.);
        x.spin.remaining = 0;
        x.racial.remaining = (251 * MS) as u32;
        assert_eq!(v.racial(&mut x, &mut r, 250 * MS).unwrap(), None);
        assert!(!x.racial.queued);
        x.racial.advance(MS);
        let mut mass = 0.;
        v.row(x, &mut None, |mut y, p, mut rr| {
            assert_eq!(y.elapsed, 250 * MS);
            assert_eq!(y.reck, 0);
            assert!(y.racial.queued);
            assert_eq!(rr.racial_casts, 0.);
            v.decide(&mut y, &mut rr)?;
            assert!(!y.racial.queued);
            assert_eq!(rr.racial_casts, 1.);
            assert_eq!(y.racial.remaining as u64, 180000 * MS);
            mass += p;
            Ok(())
        })
        .unwrap();
        assert_eq!(mass, 1.);
    }

    #[test]
    fn expiry_rescales_remaining_swings_and_a_running_cooldown_without_restarting_gcd() {
        let h = model(false, true);
        let law = h.variable.as_ref().unwrap();
        let v = law.view(&h, Health::new(240_000_000).unwrap()).unwrap();
        let mut x = Point {
            hands: [3000 * MS, 3200 * MS],
            queued: Some(Action::Bloodthirst),
            ..Default::default()
        };
        x.racial.remaining = (168100 * MS) as u32;
        let fast = law.speed(&x);
        x.s.bt = 300 * MS;
        let mut mass = 0.;
        v.row(x, &mut None, |y, p, r| {
            let slow = law.speed(&y);
            assert!((slow.attack_haste / fast.attack_haste - 1.10).abs() < 1e-12);
            assert_eq!(y.elapsed, 300 * MS);
            assert_eq!(
                y.hands,
                [2900., 3100.]
                    .map(|t| (((t * slow.swing_time).trunc() / fast.swing_time) as u64 - 200) * MS)
            );
            assert_eq!(
                y.s.bt,
                ((200. * (slow.attack_haste / fast.attack_haste)) as u64 - 200) * MS
            );
            assert!((r.racial_time - 0.1).abs() < 1e-12);
            mass += p;
            Ok(())
        })
        .unwrap();
        assert_eq!(mass, 1.);
    }

    #[test]
    fn both_solvers_clip_the_first_window_and_only_rearm_with_reck() {
        for thane in [true, false] {
            for reck in [false, true] {
                let models = [model(thane, reck)];
                let exact = models[0].exact(2_013_000, 150000).unwrap();
                let n = f64::from(reck);
                assert!((exact.racial_seconds - 2.013 * n).abs() < 1e-9);
                assert!((exact.racial_casts - n).abs() < 1e-9);
                for (d, casts) in [(16, 1.), (179, 1.), (220, 2.)] {
                    let solve = |threads| {
                        Horizon::compare(&models, d * 1_000_000, 68, 16, threads)
                            .unwrap()
                            .0
                    };
                    let a = solve(1);
                    assert_eq!(a, solve(4));
                    assert_eq!(a[0].racial_casts, casts * n);
                    assert!((a[0].racial_seconds - 12. * casts * n).abs() < 1e-9);
                }
            }
        }
    }
}
