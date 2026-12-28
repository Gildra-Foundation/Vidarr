//! A single refreshable aura for both charges. Its age is stored in
//! unhasted milliseconds on the same lattice as the shared cooldown.
//! Convert cumulative age once, so different partitions of the same
//! elapsed time cannot produce different states by rounding.
use super::{Action, Model, Ms, State};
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

impl Model {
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
            b.hold(1000 * blast.duration_ms, delta, |ms| self.elapsed(ms))?;
        }
        Ok(branches)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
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
