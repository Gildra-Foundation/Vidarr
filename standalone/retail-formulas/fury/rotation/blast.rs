//! A single refreshable aura for both charges. Its age is stored in
//! unhasted milliseconds on the same lattice as the shared cooldown.
//! Convert cumulative age once, so different partitions of the same
//! elapsed time cannot produce different states by rounding.
use super::{Action, Model, Ms, Rage, State};
use crate::Error;

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Hash, Debug)]
pub(super) struct Stacks {
    pub count: u8,
    age: u16,
}

#[derive(Clone, Copy, Default)]
pub(super) struct Branch {
    pub next: Stacks,
    pub probability: f64,
    pub granted: bool,
    pub wasted: bool,
    pub expired: u8,
    pub seconds: f64,
}

impl Stacks {
    /// buff.cpp:2242,2532. Reapplying at the cap refreshes duration.
    pub fn grant(&mut self, cap: u8) -> bool {
        self.age = 0;
        let waste = self.count == cap;
        self.count += u8::from(!waste);
        waste
    }

    fn spend(&mut self) -> Result<(), Error> {
        self.count = self.count.checked_sub(1).ok_or(Error::Entry)?;
        if self.count == 0 {
            self.age = 0;
        }
        Ok(())
    }

    fn remains(self, duration_us: u64, elapsed: impl Fn(Ms) -> u64) -> u64 {
        if self.count == 0 {
            0
        } else {
            duration_us.saturating_sub(elapsed(self.age.into()))
        }
    }
}

impl Branch {
    fn hold_folded(&mut self, elapsed_us: u64) {
        self.next.age = 0;
        if self.next.count > 0 {
            self.seconds = elapsed_us as f64 / 1e6;
        }
    }

    fn hold(
        &mut self,
        duration_us: u64,
        delta: Ms,
        elapsed: impl Fn(Ms) -> u64,
    ) -> Result<(), Error> {
        if self.next.count == 0 {
            return Ok(());
        }
        let age = u64::from(self.next.age) + delta;
        self.seconds = self.next.remains(duration_us, &elapsed).min(elapsed(delta)) as f64 / 1e6;
        if elapsed(age) >= duration_us {
            self.expired = self.next.count;
            self.next = Stacks::default();
        } else {
            self.next.age = age.try_into().map_err(|_| Error::Overflow)?;
        }
        Ok(())
    }
}

// On the Thane lattice every action takes three steps. A new grant
// refreshes both stacks and restarts the bound, including at the cap.
// Manual Avatar resets the shared cooldown. On a Bloodthirst grant at
// least one GCD has passed since the previous Clap/Blast, so at most
// 4*3 - 3 = 9 steps of work remain. Storm Surge can only speed this up.
//
// At the first grid point where the cooldown is ready a busy action can
// still occupy at most two steps. An idle row cannot skip that point
// (thunder_clock::Interval::idle). Only Rampage can precede a ready Blast
// and cannot repeat, both checked by the caller on the positive support.
// Thus the first use costs at most 9+2+3 steps, the second 12+2+3 more.
// The same cumulative rounding as Model::elapsed must stay strictly
// before expiration. No assumption about mean time between procs is used.
fn both_spent_before_expiry(gcd_us: u64, duration_ms: Ms) -> bool {
    (31 * u128::from(gcd_us) + 1) / 3 < 1000 * u128::from(duration_ms)
}

impl Model {
    // Bound the next rage balance before folding ages. Start at the cap,
    // take the largest refund and test every reachable projection after
    // both weapons. Rampage itself applies Enrage for the entire GCD.
    fn repeat_blocked(&self) -> Result<bool, Error> {
        let gcd = self.strikes.gcd_us;
        if 1000 * self.rampage.enrage_ms < gcd {
            return Ok(false);
        }
        let refund = Rage::from_points(self.rampage.refund)?;
        let Some(after) = self.rage.balance(self.rage.cap(), self.cost, refund)? else {
            return Ok(false);
        };
        let (_, hits) = self.autos.joint(gcd, gcd, 0, 1)?;
        for (incoming, probability, _) in hits {
            if probability == 0. {
                continue;
            }
            let balance = self
                .rage
                .balance(after.remaining, Rage::default(), incoming)?
                .ok_or(Error::Stats)?;
            if self
                .grid
                .project(balance.remaining)
                .iter()
                .any(|&(rage, weight)| weight > 0. && rage >= self.cost)
            {
                return Ok(false);
            }
        }
        Ok(true)
    }

    /// The caller restricts this to the single-target Avatar controls.
    /// In apl.tsv:89–96 the only difference between the
    /// urgent and ordinary Blast priorities is a group of unavailable
    /// actions (Recklessness replacements, Recklessness or Hack and Slash).
    /// Crossing the two-second priority threshold is therefore harmless.
    pub(super) fn can_fold_blast_age(&self) -> bool {
        let t = &self.strikes;
        let Some(blasts) = &self.blast else {
            return false;
        };
        let step = t.gcd_ms / 3;
        step > 0
            && t.gcd_ms == 3 * step
            && t.recharge % step == 0
            && t.ready_debt % step == 0
            && self
                .execute
                .as_ref()
                .is_none_or(|e| e[0].base_cooldown_ms % step == 0)
            && crate::spell(6343)
                .and_then(|s| s.timing.cooldown_ms)
                .is_some_and(|full| full <= 4 * t.gcd_ms)
            && !self.recklessness
            && !self.replaced
            && self.bleed.is_none()
            && self.sd.is_none()
            && self.wrath
            && self.rampage.reset_chance == 0.
            && self.weapon_bins == 1
            && self.repeat_blocked() == Ok(true)
            && self.lightning.iter().all(|l| l.rage == Rage::default())
            && self
                .clap
                .as_ref()
                .is_some_and(|c| c[0].cost == Rage::default())
            && blasts.iter().all(|b| {
                b.max_stacks == 2
                    && b.cost == Rage::default()
                    && both_spent_before_expiry(t.gcd_us, b.duration_ms)
            })
    }

    pub(super) fn blast_remains(&self, stacks: Stacks) -> f64 {
        self.blast.as_ref().map_or(0., |b| {
            stacks.remains(1000 * b[0].duration_ms, |ms| self.elapsed(ms)) as f64 / 1e6
        })
    }

    pub(super) fn charges(
        &self,
        s: State,
        action: Option<Action>,
        delta: Ms,
    ) -> Result<[Branch; 2], Error> {
        let mut branches = [
            Branch {
                probability: 1.,
                next: s.blast,
                ..Default::default()
            },
            Branch::default(),
        ];
        let Some([blast, _]) = self.blast.as_ref() else {
            return Ok(branches);
        };
        match action {
            Some(Action::Bloodthirst | Action::Bloodbath) => {
                // Independent of critical strike and Enrage. Neither
                // hand nor any child action gives an additional check.
                branches[0].probability = 1. - blast.chance;
                let mut next = s.blast;
                branches[1] = Branch {
                    probability: blast.chance,
                    granted: true,
                    wasted: next.grant(blast.max_stacks),
                    next,
                    ..Default::default()
                };
            }
            Some(Action::ThunderBlast) => branches[0].next.spend()?,
            _ => {}
        }
        for b in &mut branches {
            if self.fold_blast_age {
                b.hold_folded(self.elapsed(delta));
            } else {
                b.hold(1000 * blast.duration_ms, delta, |ms| self.elapsed(ms))?;
            }
        }
        Ok(branches)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn urgency_cannot_change_a_ready_blast_with_no_replacements_or_resets() {
        use super::super::{Branch as Hero, Conditions, Priority};
        let policy = Priority::prepare(Hero::Thane).unwrap();
        for (rage, expected) in [
            (99.95, Action::ThunderBlast),
            (100., Action::Rampage),
            (130., Action::Rampage),
        ] {
            for avatar_remains in [0., 1.99, 2., 5.] {
                for thunder_blast_remains in [1.99, 2., 15.] {
                    let chosen = policy
                        .choose(
                            Conditions {
                                enrage_remains: 3.,
                                rage,
                                avatar_remains,
                                thunder_blast_stacks: 1,
                                thunder_blast_remains,
                                wrath_and_fury: true,
                                ..Default::default()
                            },
                            |a| {
                                matches!(
                                    a,
                                    Action::ThunderBlast
                                        | Action::Rampage
                                        | Action::RagingBlow
                                        | Action::Bloodthirst
                                        | Action::Execute
                                )
                            },
                        )
                        .unwrap();
                    assert_eq!(chosen, Some(expected));
                }
            }
        }
    }

    #[test]
    fn age_bound_covers_both_profiles_and_excludes_expiry_at_the_last_use() {
        for g in [1_222_222, 1_184_919] {
            assert!(both_spent_before_expiry(g, 15_000));
        }
        assert!(!both_spent_before_expiry(1_500_000, 15_000));
        assert!(both_spent_before_expiry(1_199_999, 12_400));
        assert!(!both_spent_before_expiry(1_200_000, 12_400));
    }

    #[test]
    fn folded_age_preserves_stack_count_and_uptime_through_the_last_spend() {
        let mut stacks = Stacks {
            count: 2,
            age: 14_000,
        };
        let elapsed = |ms| ms * 800;
        for count in (0..=2).rev() {
            let mut exact = Branch {
                next: stacks,
                ..Default::default()
            };
            let mut folded = exact;
            exact.hold(15_000_000, 1500, elapsed).unwrap();
            folded.hold_folded(elapsed(1500));
            assert_eq!(folded.next, Stacks { count, age: 0 });
            assert_eq!(folded.seconds, exact.seconds);
            assert_eq!(folded.expired, exact.expired);
            if count > 0 {
                stacks.spend().unwrap();
            }
        }
    }

    #[test]
    fn refresh_at_cap_and_spend_only_one_share_the_same_expiry() {
        let mut b = Branch::default();
        assert!(b.next.spend().is_err());
        assert!(!b.next.grant(2));
        assert!(!b.next.grant(2));
        let elapsed = |ms| ms * 800;
        b.hold(15_000_000, 18_000, elapsed).unwrap();
        assert_eq!(b.next.remains(15_000_000, elapsed), 600_000);
        assert!(b.next.grant(2));
        b.hold(15_000_000, 1500, elapsed).unwrap();
        b.next.spend().unwrap();
        assert_eq!(b.next.remains(15_000_000, elapsed), 13_800_000);
        b.hold(15_000_000, 18_000, elapsed).unwrap();
        assert_eq!(b.seconds, 13.8);
        assert_eq!(b.expired, 1);
        assert_eq!(b.next, Stacks::default());
    }

    #[test]
    fn exact_boundary_expires_both_and_last_spend_canonicalizes_age() {
        let mut b = Branch {
            next: Stacks {
                count: 2,
                age: 13500,
            },
            ..Default::default()
        };
        let mut empty = b.next;
        empty.spend().unwrap();
        empty.spend().unwrap();
        assert_eq!(empty, Stacks::default());
        b.hold(15_000_000, 1500, |ms| ms * 1000).unwrap();
        assert_eq!(b.expired, 2);
        assert_eq!(b.seconds, 1.5);
        assert_eq!(b.next, Stacks::default());
    }
}
