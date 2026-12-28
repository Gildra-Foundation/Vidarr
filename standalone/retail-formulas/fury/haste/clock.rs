//! Exact expiry offsets in thirds of a microsecond. The Enrage clock
//! stays with the original strike law, including its crit extensions.
//! These transitions consume already known outcomes, never new rolls.
use super::{Active, Buffs, Error, Rules, Speed};

// 12 seconds, at most one Rampage per 750 ms GCD. Both grants have
// the same fourth-hit delay. Equality expires before the new grant.
const LIMIT: usize = 16;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug, Default)]
pub struct Timers {
    frenzy: [u32; LIMIT],
    stacks: u8,
    wild: u32,
    icd: u32,
    surge: u32,
    euphoria: u32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Trigger {
    /// After the fourth hand, even if a faster GCD has already ended.
    FourthRampageHit,
    /// At the end of the spell, after the last pair.
    BladestormEnd,
    /// The original RB/CB self-reset, even on a buffed Opportunist cast.
    BlowReset,
    /// Either hand. Simultaneous criticals give just one application.
    WhiteCrit,
}

impl Timers {
    pub fn buffs(&self) -> Buffs {
        Buffs {
            frenzy: self.stacks,
            violent_euphoria: self.euphoria > 0,
            surge_of_adrenaline: self.surge > 0,
        }
    }

    pub fn active(&self, current: Active) -> Active {
        Active {
            wild_strikes: self.wild > 0,
            ..current
        }
    }

    /// The ICD is checked on impact. Its expiry alone changes no speed.
    pub fn next_change(&self) -> Option<u64> {
        [self.wild, self.surge, self.euphoria, self.frenzy[0]]
            .into_iter()
            .filter(|&t| t != 0)
            .min()
            .map(u64::from)
    }

    pub fn advance(&mut self, thirds: u64) {
        let elapsed = thirds.min(u64::from(u32::MAX)) as u32;
        for t in [
            &mut self.wild,
            &mut self.icd,
            &mut self.surge,
            &mut self.euphoria,
        ] {
            *t = t.saturating_sub(elapsed);
        }
        if self.stacks == 0 {
            return;
        }
        let mut due = 0;
        let mut n = 0;
        for i in 0..LIMIT {
            let left = self.frenzy[i];
            if left == 0 {
                break;
            }
            if left <= elapsed {
                due += 1;
            } else {
                self.frenzy[i - due] = left - elapsed;
            }
            n += 1;
        }
        // buff.cpp:2254,2897. At zero stacks the remaining expiration
        // records, including those from overflow, are all cancelled.
        self.stacks = self.stacks.saturating_sub(due as u8);
        let keep = if self.stacks == 0 { 0 } else { n - due };
        self.frenzy[keep..n].fill(0);
    }
}

impl Rules {
    pub fn wild_ready(&self, t: &Timers) -> bool {
        self.wild_ms != 0 && t.icd == 0
    }

    pub fn grant(&self, t: &mut Timers, trigger: Trigger) -> Result<(), Error> {
        let time = |ms: u64| {
            u32::try_from(ms.checked_mul(3000).ok_or(Error::Overflow)?).map_err(|_| Error::Overflow)
        };
        match trigger {
            Trigger::WhiteCrit if self.wild_ready(t) => {
                let (wild, icd) = (time(self.wild_ms)?, time(self.wild_icd_ms)?);
                t.wild = wild;
                t.icd = icd;
            }
            Trigger::BlowReset => t.surge = time(self.surge_ms)?,
            Trigger::BladestormEnd => t.euphoria = time(self.euphoria_ms)?,
            Trigger::FourthRampageHit if self.frenzy_max > 0 => {
                // sc_warrior.cpp:8410–8412 disables removal of older
                // expirations at the cap. The next expiry still costs a stack.
                let slot = t.frenzy.iter_mut().find(|x| **x == 0).ok_or(Error::Stats)?;
                *slot = time(self.frenzy_ms)?;
                t.stacks = (t.stacks + 1).min(self.frenzy_max);
            }
            _ => (),
        }
        Ok(())
    }
}

impl Speed {
    /// Retain the unfinished fraction of each weapon swing and dynamic
    /// recharge. GCD and non-hasted cooldowns keep their old deadlines.
    /// Use the engine's thirds until the final rounding at a boundary.
    pub fn rescale<const N: usize>(
        self,
        next: Speed,
        swings: [u64; 2],
        cooldowns: [u64; N],
    ) -> Result<([u64; 2], [u64; N]), Error> {
        fn adjust<const N: usize>(
            mut times: [u64; N],
            old: f64,
            new: f64,
        ) -> Result<[u64; N], Error> {
            if !old.is_finite() || old <= 0. || !new.is_finite() || new <= 0. {
                return Err(Error::Stats);
            }
            if old != new {
                for t in &mut times {
                    let scaled = (*t as f64 * new / old).round();
                    if !scaled.is_finite() || scaled >= u64::MAX as f64 {
                        return Err(Error::Overflow);
                    }
                    *t = scaled as u64;
                }
            }
            Ok(times)
        }
        Ok((
            adjust(swings, self.swing_time, next.swing_time)?,
            adjust(cooldowns, self.attack_haste, next.attack_haste)?,
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::{Trigger::*, *};
    use crate::fury::Fury;

    fn rules() -> Rules {
        Fury::new(&[(112224, 2), (112275, 1), (136076, 1), (136449, 1)])
            .unwrap()
            .haste_rules()
            .unwrap()
    }

    #[test]
    fn only_a_ready_crit_refreshes_both_hands_even_when_wild_is_still_active() {
        let r = rules();
        let mut t = Timers::default();
        r.grant(&mut t, WhiteCrit).unwrap();
        t.advance(24_000_000 - 1);
        assert!(!r.wild_ready(&t));
        r.grant(&mut t, WhiteCrit).unwrap();
        assert_eq!(t.next_change(), Some(6_000_001));
        t.advance(1);
        assert!(r.wild_ready(&t) && t.active(Default::default()).wild_strikes);
        r.grant(&mut t, WhiteCrit).unwrap();
        assert_eq!(t.next_change(), Some(30_000_000));
        t.advance(30_000_000);
        assert_eq!(t, Timers::default());
    }

    #[test]
    fn overflow_never_delays_the_first_drop_and_zero_cancels_the_tail() {
        let r = rules();
        let mut t = Timers::default();
        for n in 1..=16 {
            r.grant(&mut t, FourthRampageHit).unwrap();
            assert_eq!(t.buffs().frenzy, n.min(10));
            t.advance(2_250_000);
        }
        assert_eq!(t.buffs().frenzy, 9);
        let mut split = t;
        t.advance(9 * 2_250_000);
        for _ in 0..9 {
            split.advance(2_249_999);
            assert_eq!(split.next_change(), Some(1));
            split.advance(1);
        }
        assert_eq!(t, Timers::default());
        assert_eq!(split, t);
    }

    #[test]
    fn auto_only_and_general_changes_preserve_distinct_remaining_fractions() {
        let f = Fury::new(&[(136076, 1), (136449, 1)]).unwrap();
        let s = f.precombat("pandaren", &[], false).unwrap();
        let r = f.haste_rules().unwrap();
        let mut t = Timers::default();
        let speed = |t: Timers| {
            r.speed(&s, t.active(Default::default()), t.buffs())
                .unwrap()
        };
        let initial = speed(t);
        r.grant(&mut t, BlowReset).unwrap();
        let a = speed(t);
        let (hands, cd) = initial.rescale(a, [0, 3_900_000], [3_450_000]).unwrap();
        assert_eq!(hands, [0, 3_000_000]);
        assert_eq!(cd, [3_450_000]);
        r.grant(&mut t, BladestormEnd).unwrap();
        let b = speed(t);
        assert_eq!(
            a.rescale(b, hands, cd).unwrap(),
            ([0, 2_608_696], [3_000_000])
        );
        assert_eq!(t.next_change(), Some(18_000_000));
        t.advance(18_000_000);
        assert_eq!(t.next_change(), Some(6_000_000));
        assert_eq!(b.attack_haste, speed(t).attack_haste);
        assert_eq!(speed(t).swing_damage, 1.);
        t.advance(6_000_000);
        assert_eq!(speed(t), initial);
    }
}
